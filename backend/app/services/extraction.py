import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from decimal import Decimal, InvalidOperation

import fitz
from openai import OpenAI

from ..config import settings
from ..schemas import ExtractedInvoice


def read_pdf_text(path: Path) -> tuple[str, str]:
    """Extract native PDF text; use installed Tesseract when a scan has little text."""
    pages: list[str] = []
    with fitz.open(path) as document:
        for page in document:
            pages.append(page.get_text("text"))
        text = "\n".join(pages).strip()
        if len(text) >= 60:
            return text, "pymupdf"
        tesseract = shutil.which("tesseract")
        if not tesseract:
            return text, "pymupdf_empty"
        ocr_pages = []
        for index, page in enumerate(document):
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            with tempfile.NamedTemporaryFile(suffix=f"-{index}.png") as image:
                pix.save(image.name)
                result = subprocess.run([tesseract, image.name, "stdout"], capture_output=True, text=True, timeout=45)
                if result.returncode == 0:
                    ocr_pages.append(result.stdout)
        ocr_text = "\n".join(ocr_pages).strip()
        return (ocr_text, "tesseract_ocr") if ocr_text else (text, "pymupdf_empty")


def _money(value: str | None) -> Decimal | None:
    if not value:
        return None
    cleaned = value.replace(",", "").replace(" ", "")
    # Normalize common accounting notation: (123.45) means -123.45.
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    cleaned = cleaned.strip("()$€£₹")
    try:
        parsed = Decimal(cleaned)
        return -parsed if negative else parsed
    except (InvalidOperation, ValueError):
        return None


def _find(text: str, patterns: list[str]) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            return match.group(1).strip().strip(" #:")
    return None


def local_extract(text: str) -> ExtractedInvoice:
    """Conservative labelled-field parser. It never fabricates missing values."""
    vendor = _find(text, [r"^(?:vendor|supplier|sold\s+by|from)\s*:?\s*(.+)$"])
    header_vendor = False
    if not vendor:
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
        if first_line and ":" not in first_line and not re.match(r"^(?:tax\s+)?invoice|^bill\s+to|^statement|^receipt\b", first_line, re.I) and re.search(r"[A-Za-z]{3}", first_line):
            vendor, header_vendor = first_line, True
    date_value = r"(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\d{1,2}-[A-Za-z]{3,9}-\d{4})"
    number = _find(text, [r"^(?:invoice\s*(?:number|no\.?|#|ref(?:erence)?)|invoice\s*id|bill\s*(?:number|no\.?|#))\s*:?\s*([A-Z0-9][A-Z0-9\-/]+)"])
    date = _find(text, [rf"^(?:invoice\s*date|date\s*issued|issue\s*date|date)\s*:?\s*({date_value})"])
    due = _find(text, [rf"^(?:due\s*date|payment\s*due)\s*:?\s*({date_value})"])
    po = _find(text, [r"^(?:purchase\s*order(?:\s*(?:number|no\.?|#))?|po(?:\s*(?:number|no\.?|#))?)\s*:?\s*([A-Z0-9][A-Z0-9\-/]+)"])
    tax_id = _find(text, [r"^(?:tax\s*id|vat\s*(?:id|number)|gstin)\s*:?\s*([A-Z0-9\-]+)"])
    currency_match = re.search(r"\b(USD|EUR|GBP|INR|CAD|AUD)\b", text, re.I)
    currency = currency_match.group(1).upper() if currency_match else None

    def amount(labels: str) -> tuple[Decimal | None, str | None]:
        value = _find(text, [rf"^(?:{labels})\s*:?\s*(?:USD|EUR|GBP|INR|CAD|AUD)?\s*([$€£₹]?-?\(?[\d,]+(?:\.\d{{1,4}})?\)?)\s*(?:USD|EUR|GBP|INR|CAD|AUD)?\s*$"])
        return _money(value), value

    subtotal, subtotal_src = amount(r"sub\s*total|subtotal")
    tax, tax_src = amount(r"tax(?:\s*amount)?|vat|gst")
    if tax is None:
        percent_tax_source = _find(text, [r"^(?:tax|vat|gst)\s+[\d.]+\s*%\s*:\s*(?:(?:USD|EUR|GBP|INR|CAD|AUD)\s*)?([$€£₹]?-?\(?[\d,]+(?:\.\d{1,4})?\)?)\s*(?:USD|EUR|GBP|INR|CAD|AUD)?\s*$"])
        tax = _money(percent_tax_source)
        tax_src = percent_tax_source
    total, total_src = amount(r"grand\s*total|total\s*due|amount\s*due|invoice\s*total|total")
    rate_str = _find(text, [r"^(?:tax\s*rate|vat\s*rate|gst\s*rate)\s*:?\s*([\d.]+)\s*%", r"^(?:tax|vat|gst)\s+([\d.]+)\s*%\s*:"])
    rate = float(rate_str) if rate_str else None
    confidence = {key: (0.88 if val is not None else 0.0) for key, val in {
        "vendor_name": vendor, "vendor_tax_id": tax_id, "invoice_number": number, "invoice_date": date,
        "due_date": due, "po_number": po, "currency": currency, "subtotal": subtotal,
        "tax_amount": tax, "tax_rate": rate, "total": total,
    }.items()}
    if header_vendor:
        confidence["vendor_name"] = 0.72
    sources = {key: value for key, value in {
        "vendor_name": vendor, "vendor_tax_id": tax_id, "invoice_number": number, "invoice_date": date,
        "due_date": due, "po_number": po, "currency": currency, "subtotal": subtotal_src,
        "tax_amount": tax_src, "tax_rate": rate_str, "total": total_src,
    }.items() if value is not None}
    descriptions = re.findall(r"^(?:description|item description|line item)\s*:\s*(.+)$", text, re.I | re.M)
    quantities = re.findall(r"^(?:quantity|qty)\s*:\s*([\d,.]+)", text, re.I | re.M)
    prices = re.findall(r"^(?:unit price|price each)\s*:\s*[$€£₹]?([\d,.]+)", text, re.I | re.M)
    line_amounts = re.findall(r"^(?:line amount|line total|extended amount)\s*:\s*[$€£₹]?([\d,.]+)", text, re.I | re.M)
    lines = []
    for index, description in enumerate(descriptions):
        quantity = _money(quantities[index]) if index < len(quantities) else None
        unit_price = _money(prices[index]) if index < len(prices) else None
        line_amount = _money(line_amounts[index]) if index < len(line_amounts) else None
        lines.append({"description": description.strip(), "quantity": quantity, "unit_price": unit_price, "amount": line_amount})
    return ExtractedInvoice(vendor_name=vendor, vendor_tax_id=tax_id, invoice_number=number,
        invoice_date=date, due_date=due, po_number=po, currency=currency,
        subtotal=subtotal, tax_amount=tax, tax_rate=rate, total=total,
        line_items=lines,
        field_confidence=confidence, source_snippets=sources)


def extract_invoice(path: Path) -> tuple[ExtractedInvoice, str, str]:
    text, text_method = read_pdf_text(path)
    if not text.strip():
        raise ValueError("No readable text was found in the PDF. Install Tesseract OCR for scanned documents or review this file manually.")
    if settings.openai_api_key:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            response = client.beta.chat.completions.parse(
                model=settings.openai_model,
                temperature=0,
                response_format=ExtractedInvoice,
                messages=[
                    {"role": "system", "content": "Extract invoice data from the provided text. Return a JSON object matching the requested invoice fields. Use null for absent values; never infer missing values. Include line_items, field_confidence (0-1), and source_snippets. Do not calculate totals."},
                    {"role": "user", "content": "Extract these fields: vendor_name, vendor_tax_id, invoice_number, invoice_date, due_date, po_number, currency, subtotal, tax_amount, tax_rate, total, line_items (description, quantity, unit_price, amount), field_confidence, source_snippets.\n\nInvoice text:\n" + text[:30000]},
                ],
            )
            extracted = response.choices[0].message.parsed
            if not extracted:
                raise ValueError("The model returned no structured invoice data")
            return extracted, "openai_structured", text_method
        except Exception:
            # A model outage/invalid result degrades to the explicitly labelled local parser.
            pass
    return local_extract(text), "local_fallback", text_method

