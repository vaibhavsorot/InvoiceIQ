# InvoiceIQ

InvoiceIQ is a runnable accounts-payable workflow for the Zamp AI Solutions Analyst take-home (PS-1). It accepts real PDF files, extracts invoice fields, verifies vendors, matches purchase orders, detects duplicates, runs deterministic financial checks, explains a decision, and records processing and human-review events in SQLite.

## What works

- PDF upload with size/type checks, safe generated storage names, SHA-256 fingerprints, and an original-file preview.
- PyMuPDF text extraction. If the document has little native text, the backend invokes Tesseract OCR when available. The Docker image includes Tesseract. OCR was not locally verified because Tesseract is not installed in this environment; without it, a no-text scan fails visibly.
- Optional OpenAI extraction (`OPENAI_API_KEY`) requesting JSON and validating the result with Pydantic. Without a key, the conservative labeled-field parser is used and recorded as `local_fallback`.
- Vendor approval/tax-ID checks, exact PO match and a cautious unique vendor/currency fallback, duplicate checks by file hash and vendor + normalized invoice number, remaining PO balance checks, and configurable monetary tolerance.
- Decimal-based monetary calculations, stored explanations, structured processing stage events, SSE updates, and persistent audit history.
- Review decisions with a required comment, invoice history, dashboard metrics derived from the database, five synthetic PDF scenarios, and SQLite persistence.

This is a single-organization interview/demo app. It does not connect to an ERP or implement production identity management or payment execution. Set `DEMO_ACCESS_PASSWORD` in the hosting dashboard before sharing a public demo; the browser will prompt for username `demo` and that password. For production, use your organization's identity provider and a managed database/object store for multi-instance use.

## Local setup

Requirements: Python 3.11+, Node.js 20+, npm.

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Optional: copy .env.example to .env and add OPENAI_API_KEY for model extraction.
uvicorn app.main:app --reload --port 8000
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The frontend proxies `/api` calls to FastAPI at `http://127.0.0.1:8000`. On first backend start, InvoiceIQ creates `backend/invoiceiq.db`, adds the demonstration vendor/PO master data, and writes the sample PDFs to `backend/storage/samples/`.

## Configuration

Copy [`backend/.env.example`](backend/.env.example) to `backend/.env`. No OpenAI key is required for local operation.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | SQLite file in `backend/` | SQLAlchemy database URL; use PostgreSQL for multi-instance production |
| `STORAGE_DIR` | `backend/storage` | Original uploaded PDFs and generated sample files |
| `MAX_UPLOAD_MB` | `15` | Maximum PDF size |
| `MONETARY_TOLERANCE` | `5.00` | Maximum variance allowed against the remaining PO balance |
| `OPENAI_API_KEY` | unset | Enables OpenAI extraction; never committed to source |
| `OPENAI_MODEL` | `gpt-4o-mini` | Structured extraction model |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | CORS origin for local development |
| `DEMO_ACCESS_PASSWORD` | unset | Optional HTTP Basic password gate; required before exposing a public demo |

When `OPENAI_API_KEY` is absent or the model call/response fails, InvoiceIQ falls back to its local parser. The method stored on the invoice makes this visible; it never labels local parsing as AI.

## Run checks

```bash
cd backend
source .venv/bin/activate
pytest -q
cd ../frontend
npm run build
```

See [TESTING.md](TESTING.md) for coverage and live-demo checks.

## Live demo scenarios

Open **Upload invoice** and process these sample PDFs:

1. **Clean invoice**: approved vendor, exact `PO-8831` match, valid arithmetic, and a standard approval decision.
2. **Duplicate invoice**: upload the clean invoice first, then this differently formatted PDF with the same vendor and invoice number. It is rejected by the business-key duplicate rule (even though the PDF bytes differ).
3. **Amount mismatch**: exceeds the PO's remaining balance and goes to review with the calculated overage.
4. **Missing information**: invoice number and PO reference are absent; the app preserves nulls and routes it for a person to resolve.
5. **Unapproved vendor**: rejected against the vendor master.

For a clean demonstration, start from an empty demo database and process Clean invoice first. Then process Duplicate invoice (different PDF bytes, same vendor and invoice number), Amount mismatch, Missing information, and Unapproved vendor. Avoid uploading the same sample twice when you intend to demonstrate its designed scenario: exact repeated bytes are correctly rejected as a duplicate.

Click a row to inspect the original PDF, extraction method and confidence, PO comparison, financial rules, timeline, and audit log. From the review queue, add a comment and approve/reject; the manual action is recorded.

## Reset demo data safely

The reset command is **never run during startup**. Stop the backend first with `Ctrl+C` in its terminal. From the `backend/` directory, run:

```bash
python -m app.reset_demo --confirm
```

Read the printed changes and type `RESET INVOICEIQ DEMO` at the prompt. The command refuses to continue without both the flag and exact phrase, and refuses while an InvoiceIQ process holds the SQLite database lock.

For an existing database it first makes a timestamped, integrity-checked SQLite backup under `backend/backups/`. It checkpoints and closes SQLite, builds a separately seeded replacement, then atomically installs that replacement. It resets invoice/history/decision/audit rows to the original three vendors and four purchase orders. It keeps the uploaded PDF files on disk; PDFs uploaded before the reset will no longer have database records. The five synthetic sample PDFs remain available. If anything fails before replacement, the existing database is left in place and the backup remains available.

Do not run this command against a production database. It supports file-backed SQLite only; it does not reset PostgreSQL.

## API and application structure

- Interactive API docs: <http://localhost:8000/docs>
- Health: `GET /api/health`
- Dashboard: `GET /api/dashboard`
- Upload: `POST /api/invoices`
- Live events: `GET /api/processing/{processing_id}/events` (SSE)
- History/detail/review: `/api/invoices`, `/api/invoices/{id}`, `/api/review-queue`, `/api/invoices/{id}/review`

See [ARCHITECTURE.md](ARCHITECTURE.md), [BUSINESS_RULES.md](BUSINESS_RULES.md), and [INTERVIEW_QA.md](INTERVIEW_QA.md) for design rationale, decision behavior, and interview preparation. [DEMO_SCRIPT.md](DEMO_SCRIPT.md) is a five-minute interview walkthrough.

## Docker and Render

Build and run the single-container app:

```bash
docker build -t invoiceiq .
docker run --rm -p 8000:8000 \
  -e DATABASE_URL=sqlite:////app/backend/storage/invoiceiq.db \
  -e STORAGE_DIR=/app/backend/storage \
  -v invoiceiq-data:/app/backend/storage invoiceiq
```

Open <http://localhost:8000>. The named volume keeps both the SQLite file and uploaded PDFs across container restarts. For Render, the included [`render.yaml`](render.yaml) creates a Docker web service and a persistent disk mounted at `/app/backend/storage`. Set `OPENAI_API_KEY` in the Render dashboard only if you want model extraction. Do not commit `.env` or API keys. Deployment has not been performed from this workspace.

For production, replace the demo SQLite deployment with PostgreSQL, use managed object storage, add SSO/RBAC and retention controls, and run multiple workers only with a shared database and durable event mechanism. Current SSE delivery polls persisted event rows, so each event survives a process restart while a client is connected.
