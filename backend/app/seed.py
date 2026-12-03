from pathlib import Path
import fitz
from sqlalchemy import select
from .config import settings
from .database import Base, SessionLocal, engine
from .models import Vendor, PurchaseOrder, PurchaseOrderLine
from .services.normalization import normalize_name


SAMPLES = {
    "clean": {
        "name": "01-clean-invoice.pdf", "title": "INVOICE", "text": [
            "Vendor: Acme Office Supplies", "Tax ID: US-ACME-100", "Invoice Number: INV-2048",
            "Invoice Date: 2026-11-10", "Due Date: 2026-12-10", "PO Number: PO-8831", "Currency: USD",
            "Description: Printer paper and toner", "Quantity: 10", "Unit Price: 100.00", "Line Amount: 1000.00",
            "Subtotal: 1000.00", "Tax Rate: 8%", "Tax: 80.00", "Total: 1080.00",
        ],
    },
    "duplicate": {
        "name": "02-duplicate-invoice.pdf", "title": "TAX INVOICE", "text": [
            "Supplier: Acme Office Supplies", "Supplier Tax ID: US-ACME-100", "Invoice No: INV-2048",
            "Date Issued: 2026-11-10", "Purchase Order: PO-8831", "USD",
            "Description: Printer paper and toner", "Subtotal: $1,000.00", "VAT 8%: $80.00", "Grand Total: $1,080.00",
        ],
    },
    "mismatch": {
        "name": "03-amount-mismatch.pdf", "title": "INVOICE", "text": [
            "Vendor: Acme Office Supplies", "Tax ID: US-ACME-100", "Invoice Number: INV-2099",
            "Invoice Date: 2026-11-20", "PO Number: PO-8831", "Currency: USD",
            "Description: Annual equipment bundle", "Quantity: 1", "Unit Price: 4800.00", "Line Amount: 4800.00",
            "Subtotal: 4800.00", "Tax: 384.00", "Total: 5184.00",
        ],
    },
    "missing": {
        "name": "04-missing-information.pdf", "title": "INVOICE", "text": [
            "Vendor: Northstar Digital", "Tax ID: US-NSD-210", "Invoice Date: 2026-11-21", "Currency: USD",
            "Description: Cloud support services", "Subtotal: 2400.00", "Tax: 192.00", "Total: 2592.00",
            "Payment due within 30 days",
        ],
    },
    "unapproved": {
        "name": "05-unapproved-vendor.pdf", "title": "INVOICE", "text": [
            "Vendor: Unapproved Supplier Co", "Tax ID: US-USC-909", "Invoice Number: USC-7021",
            "Invoice Date: 2026-11-22", "PO Number: PO-9910", "Currency: USD",
            "Description: Facility maintenance", "Subtotal: 600.00", "Tax: 48.00", "Total: 648.00",
        ],
    },
}


def make_pdf(path: Path, title: str, lines: list[str], layout: int = 0):
    page = fitz.open()
    sheet = page.new_page(width=612, height=792)
    sheet.insert_text((52, 58), title, fontsize=22, fontname="hebo", color=(0.12, 0.22, 0.17))
    sheet.draw_line((52, 75), (560, 75), color=(0.5, 0.6, 0.52), width=1)
    y = 111
    for line in lines:
        # Alternate layout is a compact two-column-like label/value presentation.
        sheet.insert_text((52 if layout == 0 else 72, y), line, fontsize=11, fontname="helv")
        y += 25 if layout == 0 else 29
    sheet.insert_text((52, 745), "Synthetic demonstration document · InvoiceIQ", fontsize=8, color=(0.48, 0.5, 0.48))
    page.save(path)
    page.close()


def ensure_samples():
    samples_dir = settings.storage_dir / "samples"
    samples_dir.mkdir(parents=True, exist_ok=True)
    for index, item in enumerate(SAMPLES.values()):
        target = samples_dir / item["name"]
        if not target.exists():
            make_pdf(target, item["title"], item["text"], layout=index % 2)


def seed_database():
    Base.metadata.create_all(bind=engine)
    ensure_samples()
    db = SessionLocal()
    try:
        if db.scalar(select(Vendor.id).limit(1)) is not None:
            return
        vendors = [
            Vendor(name="Acme Office Supplies", normalized_name=normalize_name("Acme Office Supplies"), tax_id="US-ACME-100", approved=True),
            Vendor(name="Northstar Digital", normalized_name=normalize_name("Northstar Digital"), tax_id="US-NSD-210", approved=True),
            Vendor(name="Unapproved Supplier Co", normalized_name=normalize_name("Unapproved Supplier Co"), tax_id="US-USC-909", approved=False),
        ]
        db.add_all(vendors)
        db.flush()
        po_data = [
            ("PO-8831", vendors[0], 4000.00, "USD", "Printer paper and toner", 20, 200.00),
            ("PO-8844", vendors[0], 1500.00, "USD", "Office furniture", 3, 500.00),
            ("PO-4402", vendors[1], 6000.00, "USD", "Cloud support services", 12, 500.00),
            ("PO-9910", vendors[2], 2000.00, "USD", "Facility maintenance", 4, 500.00),
        ]
        for number, vendor, total, currency, description, quantity, price in po_data:
            po = PurchaseOrder(number=number, vendor=vendor, currency=currency, total_amount=total, status="open")
            po.lines.append(PurchaseOrderLine(description=description, quantity=quantity, unit_price=price, amount=quantity * price))
            db.add(po)
        db.commit()
    finally:
        db.close()
