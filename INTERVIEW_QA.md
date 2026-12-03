# InvoiceIQ — interview questions and answers

## Why this architecture?

A small React UI makes the operational result visible, while FastAPI owns PDF intake, extraction orchestration, deterministic business rules, persistence, and the audit trail. SQLite and local storage keep the single-process demo simple to run. The SSE stream is backed by persisted stage events, so the UI shows work that actually happened.

## How does invoice extraction work?

PyMuPDF reads text-based PDFs. When `OPENAI_API_KEY` is configured, the backend asks the configured OpenAI model for fields matching a Pydantic schema. If the key is absent or the model call/response fails, a labeled local parser extracts conservative labeled fields and leaves absent values empty. The Docker image includes Tesseract for scanned PDFs; scanned-PDF OCR has not been verified in this local environment.

## What does AI do versus deterministic code?

The optional model proposes invoice fields from extracted PDF text. Python validates vendors, PO relationships, duplicate identity, arithmetic, PO remaining balance, and the final outcome. AI does not decide whether an invoice is approved.

## How does duplicate detection work?

The app first compares SHA-256 hashes to find the same PDF bytes. It also compares verified vendor identity plus a normalized invoice number, which catches a repeated invoice after a layout or filename change. It intentionally avoids amount/date-only matching because unrelated invoices can share those values.

## How are PO amounts validated?

The app uses an exact PO reference when present. If it is missing, it uses a candidate only when one open PO uniquely matches the verified vendor and currency; ambiguous or absent matches go to review. Previously approved invoice totals are subtracted from the PO authorization before the current invoice is compared, with a configured tolerance.

## How are uncertain extractions handled?

Missing required fields, missing financial inputs, low extraction confidence, and ambiguous PO matches route to human review. The local parser does not fill missing values by guessing. Model output is schema-validated, but unusual layouts still need review.

## How does the system prevent incorrect approvals?

It requires an approved vendor, valid vendor/PO relationship, required invoice fields, a unique invoice, reconciled available arithmetic, a matching currency, and an invoice amount within the remaining PO balance plus tolerance. Missing financial evidence is a review condition. The system records its checks and reasons. This is demo decision support, not a payment authorization.

## How would this integrate with a real ERP?

Replace the seeded vendor and PO tables with authenticated read-only ERP/procurement lookups, map external IDs, and send approved decisions to a separate controlled approval queue. Keep payment execution outside this intake service, and reconcile updates using idempotency keys and an audit record.

## How would this scale?

Move from local SQLite/files to managed PostgreSQL and object storage, add a durable queue and worker pool, and use a shared event store for SSE. Add SSO/RBAC, retention, malware scanning, observability, and tenant isolation before handling real financial data.

## What are the current limitations?

The vendor/PO master is synthetic seed data. The local parser is deliberately conservative and works best with labeled fields. Tesseract is in the Docker image, but local OCR is not installed or verified here. The demo offers an optional HTTP Basic access gate via `DEMO_ACCESS_PASSWORD`; it has no full user identity/role management, ERP connection, payment execution, malware scanning, or production retention controls. The workspace database already contains demo history; it was preserved rather than reset.
