import time
import fitz

from app.database import SessionLocal
from app.models import AuditLog, Invoice


def upload_sample(client, scenario):
    response = client.get(f"/api/samples/{scenario}")
    assert response.status_code == 200
    return client.post("/api/invoices", files={"file": (f"{scenario}.pdf", response.content, "application/pdf")})


def invoice_detail(client, invoice_id):
    for _ in range(30):
        response = client.get(f"/api/invoices/{invoice_id}")
        assert response.status_code == 200
        if response.json()["status"] != "processing":
            return response.json()
        time.sleep(0.05)
    raise AssertionError("Background invoice processing did not finish")


def test_normal_pdf_upload_extracts_matches_and_approves(client):
    uploaded = upload_sample(client, "clean")
    assert uploaded.status_code == 202
    invoice_id = uploaded.json()["invoice_id"]
    detail = invoice_detail(client, invoice_id)
    assert detail["status"] == "approved"
    assert detail["vendor_name"] == "Acme Office Supplies"
    assert detail["invoice_number"] == "INV-2048"
    assert detail["po_number"] == "PO-8831"
    assert detail["extraction_method"] == "local_fallback"
    assert detail["purchase_order"]["number"] == "PO-8831"
    assert detail["line_items"][0]["amount"] == 1000.0
    assert any(event["stage"] == "financial_validation" and event["status"] == "completed" for event in detail["processing_events"])


def test_business_duplicate_is_rejected_even_with_different_pdf_bytes(client):
    clean = upload_sample(client, "clean")
    assert invoice_detail(client, clean.json()["invoice_id"])["status"] == "approved"
    duplicate = upload_sample(client, "duplicate")
    detail = invoice_detail(client, duplicate.json()["invoice_id"])
    assert detail["status"] == "rejected"
    assert "duplicate" in detail["decision_reason"].lower()
    duplicate_event = next(event for event in detail["processing_events"] if event["stage"] == "duplicate_detection" and event["status"] == "completed")
    assert duplicate_event["details"]["duplicate_type"] == "vendor_invoice_number"


def test_exact_file_hash_duplicate_is_detected(client):
    first = upload_sample(client, "clean")
    assert invoice_detail(client, first.json()["invoice_id"])["status"] == "approved"
    second = upload_sample(client, "clean")
    detail = invoice_detail(client, second.json()["invoice_id"])
    assert detail["status"] == "rejected"
    event = next(event for event in detail["processing_events"] if event["stage"] == "duplicate_detection" and event["status"] == "completed")
    assert event["details"]["duplicate_type"] == "file_hash"


def test_amount_mismatch_routes_to_review_with_deterministic_check(client):
    response = upload_sample(client, "mismatch")
    detail = invoice_detail(client, response.json()["invoice_id"])
    assert detail["status"] == "needs_review"
    po_check = next(check for check in detail["financial_checks"] if check["rule"] == "po_remaining_balance")
    assert po_check["passed"] is False
    assert po_check["overage"] > 0


def test_missing_information_is_not_invented_and_routes_to_review(client):
    response = upload_sample(client, "missing")
    detail = invoice_detail(client, response.json()["invoice_id"])
    assert detail["status"] == "needs_review"
    assert detail["invoice_number"] is None
    normalization = next(event for event in detail["processing_events"] if event["stage"] == "normalization" and event["status"] == "completed")
    assert "invoice_number" in normalization["details"]["missing_required_fields"]


def test_missing_po_with_multiple_candidates_is_ambiguous_and_requires_review(client, tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((50, 50), "Vendor: Acme Office Supplies\nInvoice Number: AC-777\nInvoice Date: 2026-11-01\nCurrency: USD\nSubtotal: 100.00\nTax: 8.00\nTotal: 108.00", fontsize=11)
    pdf_path = tmp_path / "ambiguous.pdf"
    document.save(pdf_path)
    document.close()
    response = client.post("/api/invoices", files={"file": ("ambiguous.pdf", pdf_path.read_bytes(), "application/pdf")})
    detail = invoice_detail(client, response.json()["invoice_id"])
    assert detail["status"] == "needs_review"
    po_stage = next(event for event in detail["processing_events"] if event["stage"] == "po_matching" and event["status"] == "completed")
    assert po_stage["details"]["ambiguous"] is True


def test_unapproved_vendor_is_rejected(client):
    response = upload_sample(client, "unapproved")
    detail = invoice_detail(client, response.json()["invoice_id"])
    assert detail["status"] == "rejected"
    assert "unapproved" in detail["decision_reason"].lower()


def test_manual_review_is_audited_and_updates_the_decision(client):
    response = upload_sample(client, "missing")
    invoice_id = response.json()["invoice_id"]
    assert invoice_detail(client, invoice_id)["status"] == "needs_review"
    review = client.post(f"/api/invoices/{invoice_id}/review?reviewer=Alex+Rivera", json={"decision":"approved", "comment":"Confirmed corrected PO reference in ERP."})
    assert review.status_code == 200
    final = client.get(f"/api/invoices/{invoice_id}").json()
    assert final["status"] == "approved"
    assert final["decision"]["decided_by"] == "Alex Rivera"
    assert any(log["action"] == "manual_review_decision" for log in final["audit_logs"])
    repeated = client.post(f"/api/invoices/{invoice_id}/review?reviewer=Alex+Rivera", json={"decision":"rejected", "comment":"Trying to decide twice."})
    assert repeated.status_code == 409


def test_upload_validation_and_not_found_errors(client):
    bad_type = client.post("/api/invoices", files={"file": ("invoice.txt", b"not pdf", "text/plain")})
    assert bad_type.status_code == 415
    bad_pdf = client.post("/api/invoices", files={"file": ("invoice.pdf", b"not pdf", "application/pdf")})
    assert bad_pdf.status_code == 400
    assert client.get("/api/invoices/9999").status_code == 404
    assert client.get("/api/samples/not-a-scenario").status_code == 404


def test_dashboard_uses_persisted_data_after_a_new_session(client):
    response = upload_sample(client, "clean")
    invoice_id = response.json()["invoice_id"]
    invoice_detail(client, invoice_id)
    dashboard = client.get("/api/dashboard").json()
    assert dashboard["total_processed"] == 1
    assert dashboard["approved"] == 1
    assert dashboard["total_approved_value"] == 1080.0
    with SessionLocal() as db:
        persisted = db.get(Invoice, invoice_id)
        assert persisted and persisted.status == "approved"
        assert db.query(AuditLog).filter_by(invoice_id=invoice_id).count() == 1


def test_sse_replays_real_persisted_stage_events_and_completes(client):
    response = upload_sample(client, "clean")
    processing_id = response.json()["processing_id"]
    events = client.get(f"/api/processing/{processing_id}/events")
    assert events.status_code == 200
    assert "text/event-stream" in events.headers["content-type"]
    assert '"stage": "document_extraction"' in events.text
    assert '"stage": "financial_validation"' in events.text
    assert "event: complete" in events.text



def test_missing_financial_amounts_route_to_review(client, tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((50, 50), "Vendor: Acme Office Supplies\nTax ID: US-ACME-100\nInvoice Number: AC-778\nInvoice Date: 2026-11-01\nPO Number: PO-8831\nCurrency: USD\nTotal: 108.00", fontsize=11)
    pdf_path = tmp_path / "missing_amounts.pdf"
    document.save(pdf_path)
    document.close()
    response = client.post("/api/invoices", files={"file": ("missing_amounts.pdf", pdf_path.read_bytes(), "application/pdf")})
    detail = invoice_detail(client, response.json()["invoice_id"])
    assert detail["status"] == "needs_review"
    assert "financial checks could not be completed" in detail["decision_reason"]


def test_new_upload_stores_a_portable_relative_path(client):
    uploaded = upload_sample(client, "clean")
    detail = invoice_detail(client, uploaded.json()["invoice_id"])
    assert detail["status"] == "approved"
    from app.models import Invoice
    with SessionLocal() as db:
        invoice = db.get(Invoice, uploaded.json()["invoice_id"])
        assert invoice.stored_path.startswith("invoices/")
        assert not invoice.stored_path.startswith("/")


def test_optional_demo_password_gate(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "demo_access_password", "test-only-secret")
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/health").status_code == 200
    authenticated = client.get("/api/dashboard", auth=("demo", "test-only-secret"))
    assert authenticated.status_code == 200


def test_unreadable_pdf_fails_with_clear_reason(client):
    document = fitz.open()
    document.new_page()
    import io
    output = io.BytesIO()
    document.save(output)
    document.close()
    response = client.post("/api/invoices", files={"file": ("blank.pdf", output.getvalue(), "application/pdf")})
    detail = invoice_detail(client, response.json()["invoice_id"])
    assert detail["status"] == "processing_failed"
    assert "No readable text" in detail["decision_reason"]
