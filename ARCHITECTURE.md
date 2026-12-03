# Architecture

## Runtime shape

```text
Browser (React + TypeScript)
  ├── Vite dev proxy / same-origin static build
  ├── REST: upload, dashboard, history, detail, review
  └── EventSource (SSE): persisted processing stage events
          │
          ▼
FastAPI ─ SQLAlchemy ─ SQLite (local) / configurable SQL database
  ├── upload validation + generated storage path + SHA-256
  ├── PyMuPDF text extraction → optional Tesseract OCR
  ├── OpenAI structured extraction → Pydantic validation (optional)
  ├── local labeled-field fallback (explicitly attributed)
  ├── normalization and vendor/PO/duplicate/financial rules
  └── decision, processing events, and audit logs
          │
          └── original PDF in configured storage directory
```

## Processing lifecycle

`POST /api/invoices` stores the PDF, creates an invoice and processing run, and returns a processing ID. FastAPI runs the actual workflow after the upload response. Each stage writes a `running` event and a completion/failure event to `processing_stage_events`; the SSE endpoint reads those database rows and streams them to the browser. The browser can reconnect and replay events because they have persistent IDs. The pipeline is extraction → normalization → vendor verification → PO matching → duplicate detection → financial validation → decision.

The stage details include methods, fields found, missing fields, candidate matches, hashes/duplicate type, financial checks, and decision rules. The same data is exposed in invoice details alongside PDF preview and audit history.

## Data model

- `vendors`: normalized supplier identity, tax ID, approval state.
- `purchase_orders`, `purchase_order_lines`: vendor, currency, authorized amount, and line references.
- `invoices`, `invoice_line_items`: raw extracted values, normalized fields, stored file metadata, current outcome, checks.
- `processing_runs`, `processing_stage_events`: durable run and stage status/timeline.
- `decisions`: reasons, triggered rules, PO/vendor/financial comparisons, decision actor.
- `audit_logs`: automated and human actions with actor and reason.

## AI boundaries

The optional OpenAI path extracts fields from PDF text only. JSON is validated by `ExtractedInvoice`; missing values remain null. If credentials are absent or the request/result is unusable, the app runs the local labeled-field parser and persists `local_fallback`. Financial totals, tolerances, vendor approval, PO balance, duplicate detection, and final rules are computed by Python/SQL. The model cannot approve an invoice by itself.

The text extraction layer identifies sparse text and invokes the local Tesseract executable if installed. The Docker image includes Tesseract; local users can install it to process scans. Without Tesseract, the run fails with a visible explanation instead of inventing OCR text.

## Persistence and deployment boundary

`DATABASE_URL` configures SQLAlchemy, and `STORAGE_DIR` controls files. SQLite and local disk suit a single-process demo. A multi-instance production deployment needs PostgreSQL, shared object storage, a durable queue/worker, SSO/RBAC, malware scanning, retention policies, and secret management. The Docker deployment serves the built SPA and API on one origin; Render's persistent disk keeps SQLite and uploaded documents through restarts.

## Interview rationale

- Use AI to reduce repetitive reading; use code for exact money math and policy enforcement.
- Preserve source snippets, confidence, normalized values, original PDFs, stage events, and reasons to support audit and debugging.
- Use conservative matching: exact PO first, then a unique open vendor/currency candidate; ambiguity goes to a person.
- Separate `needs_review` from rejection. Missing data and variances are not silently treated as fraud.
- Fingerprint the PDF and compare vendor + normalized invoice number so duplicate detection has both file-level and business-level evidence.
