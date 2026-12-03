from types import SimpleNamespace
import fitz

from app.services import extraction
from app.config import settings
from app.schemas import ExtractedInvoice
from app.services.extraction import local_extract
from app.services.normalization import normalize_date, normalize_invoice_number, normalize_name


def test_labeled_invoice_extraction_preserves_missing_values_and_lines():
    parsed = local_extract("""Vendor: Acme Office Supplies
Invoice Number: INV-2048
Invoice Date: 11/10/2026
Currency: USD
PO Number: PO-8831
Description: Paper
Quantity: 2
Unit Price: 12.50
Line Amount: 25.00
Subtotal: 25.00
Tax: 2.00
Total: 27.00""")
    assert parsed.vendor_name == "Acme Office Supplies"
    assert parsed.invoice_number == "INV-2048"
    assert parsed.line_items[0].amount == 25.0
    assert parsed.total == 27.0
    assert parsed.due_date is None


def test_normalization_is_conservative_and_consistent():
    assert normalize_name("Acme Office Supplies, Inc.") == "acmeofficesuppliesinc"
    assert normalize_invoice_number(" inv-2048 / A ") == "INV2048A"
    assert normalize_date("11/10/2026") == "2026-11-10"
    assert normalize_date("not a date") is None


def test_percentage_embedded_tax_label_is_parsed():
    parsed = local_extract("Vendor: Acme Office Supplies\nCurrency: USD\nSubtotal: 100.00\nVAT 8%: $8.00\nTotal: 108.00")
    assert parsed.tax_amount == 8.0
    assert parsed.tax_rate == 8.0


def test_header_vendor_and_written_date_layout_are_supported():
    parsed = local_extract("ACME OFFICE SUPPLIES\nInvoice Ref: AC-2026\nIssue Date: 10 November 2026\nCurrency: USD\nTotal: 108.00")
    assert parsed.vendor_name == "ACME OFFICE SUPPLIES"
    assert parsed.invoice_number == "AC-2026"
    assert normalize_date(parsed.invoice_date) == "2026-11-10"
    assert parsed.field_confidence.vendor_name == 0.72


def test_openai_path_requests_pydantic_structured_output(tmp_path, monkeypatch):
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((45, 50), "Vendor: Acme Office Supplies | Invoice No: INV-200 | Currency: USD | Amount Due: 123.00", fontsize=11)
    path = tmp_path / "structured.pdf"
    pdf.save(path)
    pdf.close()
    expected = ExtractedInvoice(vendor_name="Acme Office Supplies", field_confidence={"vendor_name":0.99})

    class Completions:
        def parse(self, **kwargs):
            assert kwargs["response_format"] is ExtractedInvoice
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=expected))])

    fake_client = SimpleNamespace(beta=SimpleNamespace(chat=SimpleNamespace(completions=Completions())))
    monkeypatch.setattr(extraction, "OpenAI", lambda **_: fake_client)
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    parsed, method, text_method = extraction.extract_invoice(path)
    assert method == "openai_structured"
    assert text_method == "pymupdf"
    assert parsed.vendor_name == "Acme Office Supplies"
