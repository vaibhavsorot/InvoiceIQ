import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..config import settings
from ..database import SessionLocal
from ..models import (AuditLog, Decision, Invoice, InvoiceLineItem, ProcessingRun,
                      ProcessingStageEvent, PurchaseOrder, Vendor)
from .extraction import extract_invoice
from .normalization import normalize_date, normalize_invoice_number, normalize_name

STAGES = ["document_extraction", "normalization", "vendor_verification", "po_matching", "duplicate_detection", "financial_validation", "decision"]


def _event(db: Session, run: ProcessingRun, stage: str, status: str, message: str, details: dict | None = None):
    db.add(ProcessingStageEvent(processing_run_id=run.id, stage=stage, status=status, message=message, details=details or {}))
    db.commit()


def _run_stage(db: Session, run: ProcessingRun, name: str, work):
    _event(db, run, name, "running", f"{name.replace('_', ' ').title()} started")
    try:
        details = work() or {}
        _event(db, run, name, "completed", details.pop("message", f"{name.replace('_', ' ').title()} completed"), details)
        return details
    except Exception as exc:
        _event(db, run, name, "failed", str(exc), {"error": str(exc)})
        raise


def process_invoice(processing_id: str):
    db = SessionLocal()
    try:
        invoice = db.scalar(select(Invoice).options(joinedload(Invoice.processing_run)).where(Invoice.processing_id == processing_id))
        if not invoice:
            return
        run = invoice.processing_run
        _event(db, run, "upload", "completed", "PDF accepted, stored safely, and queued for processing", {"filename": invoice.original_filename, "sha256": invoice.file_sha256})

        extracted = {}
        def extraction():
            nonlocal extracted
            stored_path = Path(invoice.stored_path)
            source_path = stored_path if stored_path.is_absolute() else settings.storage_dir / stored_path
            if not source_path.is_file() and stored_path.is_absolute():
                source_path = settings.storage_dir / "invoices" / stored_path.name
            data, method, text_method = extract_invoice(source_path)
            extracted = data.model_dump()
            invoice.extracted_data = json.loads(data.model_dump_json())
            invoice.extraction_method = method
            confidence_map = data.field_confidence.model_dump()
            source_map = data.source_snippets.model_dump(exclude_none=True)
            confidence_values = [v for v in confidence_map.values() if v > 0]
            invoice.extraction_confidence = sum(confidence_values) / len(confidence_values) if confidence_values else 0.0
            for line in data.line_items:
                db.add(InvoiceLineItem(invoice=invoice, description=line.description, quantity=line.quantity, unit_price=line.unit_price, amount=line.amount))
            db.commit()
            return {"message": f"PDF text extracted using {text_method}; structured fields parsed using {method}", "method": method, "pdf_text_method": text_method, "field_confidence": confidence_map, "source_snippets": source_map, "fields_found": [k for k, v in extracted.items() if v is not None and k not in ("line_items", "field_confidence", "source_snippets")]}
        _run_stage(db, run, "document_extraction", extraction)

        def normalize():
            invoice.vendor_name = extracted.get("vendor_name")
            invoice.vendor_tax_id = extracted.get("vendor_tax_id")
            invoice.invoice_number = extracted.get("invoice_number")
            invoice.normalized_invoice_number = normalize_invoice_number(invoice.invoice_number)
            invoice.invoice_date = normalize_date(extracted.get("invoice_date")) or extracted.get("invoice_date")
            invoice.due_date = normalize_date(extracted.get("due_date")) or extracted.get("due_date")
            invoice.po_number = (extracted.get("po_number") or "").strip().upper() or None
            invoice.currency = (extracted.get("currency") or "").strip().upper() or None
            invoice.subtotal = extracted.get("subtotal")
            invoice.tax_amount = extracted.get("tax_amount")
            invoice.tax_rate = extracted.get("tax_rate")
            invoice.total = extracted.get("total")
            db.commit()
            missing = [field for field, value in {"vendor_name": invoice.vendor_name, "invoice_number": invoice.invoice_number, "invoice_date": invoice.invoice_date, "currency": invoice.currency, "total": invoice.total}.items() if value is None]
            return {"message": "Dates, currency, vendor, and invoice identifiers normalized; original extraction retained for audit", "normalized_invoice_number": invoice.normalized_invoice_number, "missing_required_fields": missing, "original_values_preserved": True}
        _run_stage(db, run, "normalization", normalize)

        vendor_result = {"known": False, "approved": False, "vendor_id": None}
        def verify_vendor():
            vendor = db.scalar(select(Vendor).where(Vendor.normalized_name == normalize_name(invoice.vendor_name))) if invoice.vendor_name else None
            if vendor and invoice.vendor_tax_id and vendor.tax_id and re_normalize_tax(invoice.vendor_tax_id) != re_normalize_tax(vendor.tax_id):
                vendor_result.update({"known": True, "approved": False, "vendor_id": vendor.id, "tax_mismatch": True})
                invoice.vendor_id = vendor.id
                return {"message": "Vendor name matched, but the tax identifier does not match the approved vendor record", **vendor_result}
            if vendor:
                invoice.vendor_id = vendor.id
                vendor_result.update({"known": True, "approved": vendor.approved, "vendor_id": vendor.id, "tax_mismatch": False})
            return {"message": "Vendor verified against vendor master" if vendor else "Vendor is not present in the approved vendor master", "vendor_name": invoice.vendor_name, **vendor_result}
        _run_stage(db, run, "vendor_verification", verify_vendor)

        po_result = {"matched": False, "ambiguous": False, "match_method": None, "po_id": None, "po_number": None}
        def match_po():
            orders = db.scalars(select(PurchaseOrder).options(joinedload(PurchaseOrder.vendor), joinedload(PurchaseOrder.lines)).where(PurchaseOrder.status == "open")).unique().all()
            po = None
            if invoice.po_number:
                po = db.scalar(select(PurchaseOrder).options(joinedload(PurchaseOrder.vendor), joinedload(PurchaseOrder.lines)).where(PurchaseOrder.number == invoice.po_number))
                if po:
                    po_result["match_method"] = "exact_po_number"
            elif invoice.vendor_id:
                candidates = [candidate for candidate in orders if candidate.vendor_id == invoice.vendor_id and (not invoice.currency or candidate.currency == invoice.currency)]
                if len(candidates) == 1:
                    po = candidates[0]
                    po_result["match_method"] = "unique_vendor_currency_candidate"
                elif len(candidates) > 1:
                    po_result["ambiguous"] = True
                    po_result["candidate_numbers"] = [c.number for c in candidates]
            if po:
                invoice.purchase_order_id = po.id
                po_result.update({"matched": True, "po_id": po.id, "po_number": po.number, "po_total": float(po.total_amount), "po_currency": po.currency, "vendor_match": po.vendor_id == invoice.vendor_id})
            db.commit()
            msg = f"Matched {po.number} by {po_result['match_method']}" if po else ("Multiple possible purchase orders found" if po_result["ambiguous"] else "No purchase order matched")
            return {"message": msg, **po_result}
        _run_stage(db, run, "po_matching", match_po)

        duplicate_result = {"is_duplicate": False, "duplicate_type": None, "existing_invoice_id": None}
        def detect_duplicate():
            prior_hash = db.scalar(select(Invoice).where(Invoice.id != invoice.id, Invoice.file_sha256 == invoice.file_sha256).order_by(Invoice.id).limit(1))
            prior_business = None
            if invoice.vendor_id and invoice.normalized_invoice_number:
                prior_business = db.scalar(select(Invoice).where(Invoice.id != invoice.id, Invoice.vendor_id == invoice.vendor_id, Invoice.normalized_invoice_number == invoice.normalized_invoice_number).order_by(Invoice.id).limit(1))
            prior = prior_hash or prior_business
            if prior:
                duplicate_result.update({"is_duplicate": True, "duplicate_type": "file_hash" if prior_hash else "vendor_invoice_number", "existing_invoice_id": prior.id})
            return {"message": "Previously processed duplicate found" if prior else "No matching file hash or vendor + invoice number found", **duplicate_result}
        _run_stage(db, run, "duplicate_detection", detect_duplicate)

        financial = []
        def validate_finances():
            tolerance = settings.monetary_tolerance
            if invoice.subtotal is not None and invoice.tax_amount is not None and invoice.total is not None:
                difference = (Decimal(str(invoice.subtotal)) + Decimal(str(invoice.tax_amount)) - Decimal(str(invoice.total))).quantize(Decimal("0.01"))
                reconciles = abs(difference) <= Decimal("0.02")
                financial.append({"rule": "subtotal_tax_total", "passed": reconciles, "subtotal": float(invoice.subtotal), "tax_amount": float(invoice.tax_amount), "invoice_total": float(invoice.total), "difference": float(difference), "tolerance": 0.02, "message": "Subtotal plus tax reconciles to total" if reconciles else f"Subtotal plus tax differs from total by {abs(difference):.2f}"})
            else:
                financial.append({"rule": "subtotal_tax_total", "passed": None, "message": "Subtotal, tax, or total is missing; calculation could not be completed"})
            if invoice.currency and po_result.get("po_currency"):
                passed = invoice.currency == po_result["po_currency"]
                financial.append({"rule": "currency_match", "passed": passed, "invoice_currency": invoice.currency, "po_currency": po_result["po_currency"], "message": "Currency matches PO" if passed else "Invoice currency differs from PO currency"})
            if po_result.get("matched") and invoice.total is not None:
                po = db.get(PurchaseOrder, po_result["po_id"])
                # Aggregate in Python to avoid NULL SUM semantics and keep the comparison transparent.
                prior_amounts = db.scalars(select(Invoice.total).where(Invoice.purchase_order_id == po.id, Invoice.status == "approved", Invoice.id != invoice.id)).all()
                approved_total = sum((Decimal(str(value or 0)) for value in prior_amounts), Decimal("0"))
                remaining = Decimal(str(po.total_amount)) - approved_total
                invoice_total = Decimal(str(invoice.total))
                exceeds = invoice_total > remaining + Decimal(str(tolerance))
                overage = (invoice_total - remaining).quantize(Decimal("0.01")) if exceeds else Decimal("0.00")
                financial.append({"rule": "po_remaining_balance", "passed": not exceeds, "invoice_total": float(invoice_total), "po_total": float(po.total_amount), "previously_approved": float(approved_total), "remaining_before_invoice": float(remaining), "tolerance": tolerance, "overage": float(overage), "message": f"Invoice is within remaining PO balance ({remaining:.2f} {po.currency})" if not exceeds else f"Invoice exceeds remaining PO balance by {overage:.2f} {po.currency}"})
            for line in invoice.line_items:
                if line.quantity is not None and line.unit_price is not None and line.amount is not None:
                    calculated = (Decimal(str(line.quantity)) * Decimal(str(line.unit_price))).quantize(Decimal("0.01"))
                    delta = calculated - Decimal(str(line.amount))
                    reconciles = abs(delta) <= Decimal("0.02")
                    financial.append({"rule": "line_item_calculation", "passed": reconciles, "description": line.description, "quantity": float(line.quantity), "unit_price": float(line.unit_price), "line_amount": float(line.amount), "calculated_amount": float(calculated), "difference": float(delta), "message": "Line calculation reconciles" if reconciles else "Line quantity × unit price differs from line amount"})
            invoice.financial_checks = financial
            db.commit()
            return {"message": f"Completed {len(financial)} deterministic financial checks", "checks": financial, "configured_po_tolerance": tolerance}
        _run_stage(db, run, "financial_validation", validate_finances)

        result = {"status": "needs_review", "reasons": [], "rules": []}
        def decide():
            missing = [label for label, value in {"vendor name": invoice.vendor_name, "invoice number": invoice.invoice_number, "invoice date": invoice.invoice_date, "currency": invoice.currency, "invoice total": invoice.total}.items() if not value]
            failed_checks = [check for check in financial if check.get("passed") is False]
            unavailable_checks = [check for check in financial if check.get("passed") is None]
            reasons = []
            rules = []
            if duplicate_result["is_duplicate"]:
                result["status"] = "rejected"
                reasons.append(f"Duplicate detected by {duplicate_result['duplicate_type'].replace('_', ' ')}; matching invoice #{duplicate_result['existing_invoice_id']} exists.")
                rules.append("DUPLICATE_INVOICE")
            elif not vendor_result["known"]:
                result["status"] = "rejected"
                reasons.append("Vendor is not in the vendor master and cannot be approved for payment.")
                rules.append("UNKNOWN_VENDOR")
            elif not vendor_result["approved"] or vendor_result.get("tax_mismatch"):
                result["status"] = "rejected"
                reasons.append("Vendor is unapproved or its tax identifier does not match the vendor master.")
                rules.append("UNAPPROVED_OR_MISMATCHED_VENDOR")
            else:
                if missing:
                    reasons.append("Missing required information: " + ", ".join(missing) + ".")
                    rules.append("MISSING_REQUIRED_FIELDS")
                if not po_result["matched"]:
                    reasons.append("Purchase order could not be matched." if not po_result["ambiguous"] else "More than one purchase order could match; a reviewer must choose.")
                    rules.append("PO_NOT_MATCHED" if not po_result["ambiguous"] else "AMBIGUOUS_PO_MATCH")
                if po_result["matched"] and not po_result.get("vendor_match", True):
                    reasons.append("The matched purchase order belongs to a different vendor.")
                    rules.append("PO_VENDOR_MISMATCH")
                if any(c.get("rule") == "currency_match" and c.get("passed") is False for c in failed_checks):
                    reasons.append("Invoice currency does not match the purchase order.")
                    rules.append("CURRENCY_MISMATCH")
                for check in failed_checks:
                    if check["rule"] in ("po_remaining_balance", "subtotal_tax_total", "line_item_calculation"):
                        reasons.append(check["message"] + ".")
                        rules.append(check["rule"].upper())
                if unavailable_checks:
                    reasons.append("Some financial checks could not be completed because required amounts are missing.")
                    rules.append("FINANCIAL_DATA_INCOMPLETE")
                if invoice.extraction_confidence is not None and invoice.extraction_confidence < 0.65:
                    reasons.append("Extraction confidence is low; verify the captured values against the PDF.")
                    rules.append("LOW_EXTRACTION_CONFIDENCE")
                if not reasons:
                    result["status"] = "approved"
                    reasons.append("Vendor, purchase order, required fields, uniqueness, and financial checks passed.")
                    rules.extend(["VENDOR_APPROVED", "PO_MATCHED", "FINANCIAL_CHECKS_PASSED", "NO_DUPLICATE"])
            action = {"approved": "Route to the configured payment approval queue.", "needs_review": "Hold payment and ask an AP reviewer to resolve the listed checks.", "rejected": "Block this invoice and contact the submitter if the decision is disputed."}[result["status"]]
            invoice.status = result["status"]
            invoice.decision_reason = " ".join(reasons)
            invoice.recommended_action = action
            invoice.completed_at = datetime.now(timezone.utc)
            run.status = "completed"
            run.completed_at = invoice.completed_at
            decision = Decision(invoice=invoice, status=result["status"], reasons=reasons, rules_triggered=rules,
                                comparisons={"po": po_result, "financial_checks": financial, "vendor": vendor_result, "duplicate": duplicate_result}, decided_by="InvoiceIQ deterministic rules engine")
            db.add(decision)
            db.add(AuditLog(invoice=invoice, action="automated_decision", actor="InvoiceIQ rules engine", reason=invoice.decision_reason,
                            metadata_json={"status": result["status"], "rules_triggered": rules}))
            db.commit()
            result.update({"reasons": reasons, "rules": rules})
            return {"message": f"Decision: {result['status'].replace('_', ' ').upper()}", "status": result["status"], "reasons": reasons, "rules_triggered": rules, "recommended_action": action}
        _run_stage(db, run, "decision", decide)
    except Exception as exc:
        db.rollback()
        invoice = db.scalar(select(Invoice).options(joinedload(Invoice.processing_run)).where(Invoice.processing_id == processing_id))
        if invoice:
            invoice.status = "processing_failed"
            invoice.decision_reason = f"Processing failed: {exc}"
            invoice.completed_at = datetime.now(timezone.utc)
            invoice.processing_run.status = "failed"
            invoice.processing_run.completed_at = invoice.completed_at
            db.add(AuditLog(invoice=invoice, action="processing_failed", actor="InvoiceIQ", reason=str(exc), metadata_json={}))
            db.commit()
    finally:
        db.close()


def re_normalize_tax(value: str) -> str:
    return "".join(ch for ch in value.upper() if ch.isalnum())

