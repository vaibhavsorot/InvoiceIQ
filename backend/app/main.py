import asyncio
import base64
from contextlib import asynccontextmanager
import hmac
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, joinedload

from .config import settings
from .database import SessionLocal, get_db
from .demo_lock import acquire_database_lock, release_database_lock
from .models import (AuditLog, Decision, Invoice, ProcessingRun,
                     ProcessingStageEvent, PurchaseOrder, Vendor)
from .schemas import ReviewRequest
from .seed import SAMPLES, seed_database
from .services.processing import process_invoice

@asynccontextmanager
async def lifespan(_app: FastAPI):
    lock = acquire_database_lock(settings.database_url)
    try:
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        (settings.storage_dir / "invoices").mkdir(parents=True, exist_ok=True)
        seed_database()
        yield
    finally:
        release_database_lock(lock)


app = FastAPI(title="InvoiceIQ API", version="1.0.0", description="Auditable invoice extraction and approval workflow", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def optional_demo_access_gate(request, call_next):
    password = settings.demo_access_password
    if password and request.url.path != "/api/health":
        expected = "Basic " + base64.b64encode(f"demo:{password}".encode()).decode()
        supplied = request.headers.get("authorization", "")
        if not hmac.compare_digest(supplied, expected):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="InvoiceIQ Demo"'})
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": settings.app_name}


def _summary(invoice: Invoice):
    return {"id": invoice.id, "processing_id": invoice.processing_id, "vendor_name": invoice.vendor_name,
            "invoice_number": invoice.invoice_number, "invoice_date": invoice.invoice_date,
            "currency": invoice.currency, "total": invoice.total, "po_number": invoice.po_number,
            "status": invoice.status, "created_at": invoice.created_at.isoformat() if invoice.created_at else None}


def _serialize_event(event: ProcessingStageEvent):
    return {"id": event.id, "stage": event.stage, "status": event.status, "message": event.message,
            "details": event.details or {}, "created_at": event.created_at.isoformat() if event.created_at else None}


def _invoice_detail(invoice: Invoice):
    po = invoice.purchase_order
    decision = invoice.decision
    run = invoice.processing_run
    return {**_summary(invoice), "vendor_tax_id": invoice.vendor_tax_id, "due_date": invoice.due_date,
        "subtotal": invoice.subtotal, "tax_amount": invoice.tax_amount, "tax_rate": invoice.tax_rate,
        "extraction_method": invoice.extraction_method, "extraction_confidence": invoice.extraction_confidence,
        "extracted_data": invoice.extracted_data or {}, "line_items": [{"description": line.description, "quantity": line.quantity, "unit_price": line.unit_price, "amount": line.amount} for line in invoice.line_items],
        "financial_checks": invoice.financial_checks or [], "decision_reason": invoice.decision_reason,
        "recommended_action": invoice.recommended_action, "file_url": f"/api/invoices/{invoice.id}/file",
        "purchase_order": ({"id": po.id, "number": po.number, "currency": po.currency, "total_amount": po.total_amount,
                            "vendor_name": po.vendor.name, "lines": [{"description": line.description, "quantity": line.quantity, "unit_price": line.unit_price, "amount": line.amount} for line in po.lines]} if po else None),
        "decision": ({"status": decision.status, "reasons": decision.reasons, "rules_triggered": decision.rules_triggered,
                      "comparisons": decision.comparisons, "decided_by": decision.decided_by, "decided_at": decision.decided_at.isoformat() if decision.decided_at else None} if decision else None),
        "processing_events": [_serialize_event(e) for e in sorted(run.events, key=lambda event: event.id)] if run else [],
        "audit_logs": [{"action": log.action, "actor": log.actor, "reason": log.reason, "metadata": log.metadata_json or {}, "created_at": log.created_at.isoformat() if log.created_at else None} for log in sorted(invoice.audit_logs, key=lambda item: item.id)],
        "original_filename": invoice.original_filename, "file_sha256": invoice.file_sha256,
        "completed_at": invoice.completed_at.isoformat() if invoice.completed_at else None}


def _stored_invoice_path(stored_path: str) -> Path:
    """Resolve portable relative paths and rebase legacy absolute paths by filename."""
    candidate = Path(stored_path)
    storage_root = settings.storage_dir.resolve()
    if not candidate.is_absolute():
        candidate = storage_root / candidate
    candidate = candidate.resolve()
    if not candidate.is_relative_to(storage_root):
        # Older demo rows stored an absolute path. Preserve access after relocation,
        # but only rebase the expected generated invoice filename.
        if candidate.name != f"{Path(candidate.name).stem}.pdf" or len(Path(candidate.name).stem) != 36:
            raise HTTPException(status_code=404, detail="Stored invoice file not found")
        candidate = (storage_root / "invoices" / candidate.name).resolve()
    return candidate


@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count(Invoice.id)).where(Invoice.status != "processing")) or 0
    approved = db.scalar(select(func.count(Invoice.id)).where(Invoice.status == "approved")) or 0
    rejected = db.scalar(select(func.count(Invoice.id)).where(Invoice.status == "rejected")) or 0
    reviews = db.scalar(select(func.count(Invoice.id)).where(Invoice.status == "needs_review")) or 0
    value = db.scalar(select(func.sum(Invoice.total)).where(Invoice.status == "approved")) or 0
    recent = db.scalars(select(Invoice).where(Invoice.status != "processing").order_by(Invoice.created_at.desc()).limit(6)).all()
    # The trend is calculated from persisted run dates, grouped into a compact recent activity series.
    rows = db.execute(select(func.date(Invoice.created_at), func.count(Invoice.id)).where(Invoice.status != "processing").group_by(func.date(Invoice.created_at)).order_by(func.date(Invoice.created_at).desc()).limit(7)).all()
    trend = [{"date": day, "processed": count} for day, count in reversed(rows)]
    return {"total_processed": total, "approved": approved, "rejected": rejected, "needs_review": reviews,
            "total_approved_value": round(float(value), 2), "approval_rate": round(approved / total * 100, 1) if total else 0,
            "recent_activity": [_summary(invoice) for invoice in recent], "processing_trend": trend,
            "extraction_modes": {"openai": db.scalar(select(func.count(Invoice.id)).where(Invoice.extraction_method == "openai_structured")) or 0,
                                 "local_fallback": db.scalar(select(func.count(Invoice.id)).where(Invoice.extraction_method == "local_fallback")) or 0}}


@app.get("/api/invoices")
def list_invoices(search: str = "", status: str = "", page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100), db: Session = Depends(get_db)):
    query = select(Invoice)
    if search.strip():
        term = f"%{search.strip()}%"
        query = query.where(or_(Invoice.vendor_name.ilike(term), Invoice.invoice_number.ilike(term), Invoice.po_number.ilike(term)))
    if status:
        query = query.where(Invoice.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Invoice.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_summary(invoice) for invoice in rows], "total": total, "page": page, "page_size": page_size, "pages": (total + page_size - 1) // page_size}


@app.get("/api/review-queue")
def review_queue(db: Session = Depends(get_db)):
    rows = db.scalars(select(Invoice).where(Invoice.status == "needs_review").order_by(Invoice.created_at.asc())).all()
    return {"items": [_summary(invoice) | {"decision_reason": invoice.decision_reason, "recommended_action": invoice.recommended_action} for invoice in rows], "total": len(rows)}


@app.get("/api/invoices/{invoice_id}")
def get_invoice(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.execute(select(Invoice).options(joinedload(Invoice.vendor), joinedload(Invoice.purchase_order).joinedload(PurchaseOrder.vendor), joinedload(Invoice.purchase_order).joinedload(PurchaseOrder.lines), joinedload(Invoice.line_items), joinedload(Invoice.decision), joinedload(Invoice.processing_run).joinedload(ProcessingRun.events), joinedload(Invoice.audit_logs)).where(Invoice.id == invoice_id)).unique().scalar_one_or_none()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return _invoice_detail(invoice)


@app.get("/api/invoices/{invoice_id}/file")
def invoice_file(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    path = _stored_invoice_path(invoice.stored_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Stored invoice file not found")
    return FileResponse(path, media_type="application/pdf", filename=invoice.original_filename, content_disposition_type="inline")


@app.post("/api/invoices", status_code=202)
async def upload_invoice(background_tasks: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db)):
    filename = Path(file.filename or "invoice.pdf").name
    if not filename.lower().endswith(".pdf") or file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(status_code=415, detail="Only PDF files are accepted")
    content = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"PDF exceeds the {settings.max_upload_mb} MB upload limit")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="File content is not a valid PDF")
    import hashlib
    processing_id = str(uuid.uuid4())
    digest = hashlib.sha256(content).hexdigest()
    safe_path = settings.storage_dir / "invoices" / f"{processing_id}.pdf"
    safe_path.write_bytes(content)
    invoice = Invoice(processing_id=processing_id, original_filename=filename, stored_path=f"invoices/{safe_path.name}", file_sha256=digest, status="processing")
    run = ProcessingRun(processing_id=processing_id, invoice=invoice, status="running")
    db.add(invoice)
    db.add(run)
    db.commit()
    db.refresh(invoice)
    background_tasks.add_task(process_invoice, processing_id)
    return {"invoice_id": invoice.id, "processing_id": processing_id, "status": "processing", "events_url": f"/api/processing/{processing_id}/events"}


@app.get("/api/processing/{processing_id}/events")
async def processing_events(processing_id: str, after: int = 0, last_event_id: str | None = Header(None, alias="Last-Event-ID"), db: Session = Depends(get_db)):
    run = db.scalar(select(ProcessingRun).where(ProcessingRun.processing_id == processing_id))
    if not run:
        raise HTTPException(status_code=404, detail="Processing run not found")
    async def stream():
        try:
            last_id = max(after, int(last_event_id or 0))
        except ValueError:
            last_id = after
        while True:
            with SessionLocal() as session:
                current = session.scalar(select(ProcessingRun).where(ProcessingRun.processing_id == processing_id))
                events = session.scalars(select(ProcessingStageEvent).where(ProcessingStageEvent.processing_run_id == current.id, ProcessingStageEvent.id > last_id).order_by(ProcessingStageEvent.id)).all()
                terminal = current.status in ("completed", "failed")
                payloads = [_serialize_event(event) for event in events]
                for event in events:
                    last_id = event.id
                run_status = current.status
            for payload in payloads:
                yield f"id: {payload['id']}\ndata: {json.dumps(payload)}\n\n"
            if terminal and not events:
                yield f"event: complete\ndata: {json.dumps({'status': run_status})}\n\n"
                break
            yield ": keep-alive\n\n"
            await asyncio.sleep(0.5)
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/processing/{processing_id}")
def processing_status(processing_id: str, db: Session = Depends(get_db)):
    run = db.execute(select(ProcessingRun).options(joinedload(ProcessingRun.events)).where(ProcessingRun.processing_id == processing_id)).unique().scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Processing run not found")
    return {"processing_id": processing_id, "status": run.status, "invoice_id": run.invoice_id, "stages": [_serialize_event(e) for e in sorted(run.events, key=lambda event: event.id)]}


@app.post("/api/invoices/{invoice_id}/review")
def review_invoice(invoice_id: int, body: ReviewRequest, reviewer: str = Query("AP Reviewer"), db: Session = Depends(get_db)):
    invoice = db.scalar(select(Invoice).options(joinedload(Invoice.processing_run), joinedload(Invoice.decision)).where(Invoice.id == invoice_id))
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if invoice.status != "needs_review":
        raise HTTPException(status_code=409, detail="Only invoices in the review queue can receive a manual decision")
    claimed = db.execute(update(Invoice).where(Invoice.id == invoice_id, Invoice.status == "needs_review").values(status=body.decision))
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="This invoice was already reviewed by another action")
    previous = invoice.status
    invoice.status = body.decision
    invoice.decision_reason = f"Manual {body.decision} by {reviewer}: {body.comment}"
    invoice.recommended_action = "Manual decision recorded. Continue under the organization's payment controls."
    if invoice.decision:
        invoice.decision.status = body.decision
        invoice.decision.reasons = [body.comment]
        invoice.decision.rules_triggered = (invoice.decision.rules_triggered or []) + ["HUMAN_OVERRIDE"]
        invoice.decision.decided_by = reviewer
        invoice.decision.decided_at = datetime.now(timezone.utc)
    else:
        db.add(Decision(invoice=invoice, status=body.decision, reasons=[body.comment], rules_triggered=["HUMAN_OVERRIDE"], decided_by=reviewer))
    db.add(AuditLog(invoice=invoice, action="manual_review_decision", actor=reviewer, reason=body.comment, metadata_json={"previous_status": previous, "new_status": body.decision}))
    db.add(ProcessingStageEvent(processing_run_id=invoice.processing_run.id, stage="human_review", status="completed", message=f"Manual {body.decision} recorded by {reviewer}", details={"comment": body.comment}))
    db.commit()
    return {"invoice_id": invoice.id, "status": invoice.status, "message": "Manual review decision recorded in the audit log"}


@app.get("/api/samples")
def list_samples():
    return {"items": [{"scenario": key, "filename": item["name"], "url": f"/api/samples/{key}"} for key, item in SAMPLES.items()]}


@app.get("/api/samples/{scenario}")
def sample_file(scenario: str):
    item = SAMPLES.get(scenario)
    if not item:
        raise HTTPException(status_code=404, detail="Sample scenario not found")
    path = settings.storage_dir / "samples" / item["name"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Sample document not generated yet")
    return FileResponse(path, media_type="application/pdf", filename=item["name"])


frontend_dist = Path(os.getenv("FRONTEND_DIST", "/app/frontend-dist"))
if (frontend_dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="frontend-assets")

    @app.get("/{frontend_path:path}", include_in_schema=False)
    def frontend_route(frontend_path: str):
        if frontend_path == "api" or frontend_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found")
        requested = (frontend_dist / frontend_path).resolve()
        if requested.is_relative_to(frontend_dist.resolve()) and requested.is_file():
            return FileResponse(requested)
        return FileResponse(frontend_dist / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def app_root():
        return JSONResponse({"name": "InvoiceIQ API", "docs": "/docs", "health": "/api/health"})
