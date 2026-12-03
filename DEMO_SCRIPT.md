# Five-minute interview demo

## 0:00–0:35 — Frame the problem

“InvoiceIQ automates the repetitive intake checks while keeping money math deterministic and exceptions reviewable. The original PDF, extraction method, checks, and decisions are persisted so we can explain every outcome.”

## 0:35–1:25 — Clean approval

Open **Upload invoice**, choose **Clean invoice**, and point out that it is a generated PDF uploaded through the same endpoint as a user document. Follow the live event stream through text extraction, normalization, vendor verification, PO matching, duplicate check, arithmetic, and decision. Open the result and show the PDF preview, `local_fallback` label, PO comparison, and audit event.

## 1:25–2:05 — Duplicate detection

Choose **Duplicate invoice**. Explain that it uses a different layout and file hash but repeats the same normalized vendor/invoice number; the business duplicate rule catches it without relying on file hash alone. Show the rejected decision and reference to the earlier invoice.

## 2:05–2:50 — Financial exception

Choose **Amount mismatch**. Open its PO check and show the remaining PO balance after prior approved amounts. The Python rule computes the overage and routes it to `needs_review`; the model is not performing arithmetic.

## 2:50–3:35 — Missing field and reviewer

Choose **Missing information**. Show that invoice number remains empty and PO matching is cautious/ambiguous as appropriate. Open Review queue, add a comment tied to evidence, and record a human decision. Show the new audit entry.

## 3:35–4:05 — Vendor rule

Choose **Unapproved vendor** and show the explicit rejection reason from the vendor master.

## 4:05–5:00 — Dashboard and design explanation

Return to Overview and show that counts, approval value, chart, and recent activity come from the database. Explain the boundary: OpenAI is optional field extraction; Pydantic validates shape; local parser is honestly labeled; Python/SQL own deterministic checks; reviewers handle uncertainty. Mention limits: demo vendor/PO master, no ERP sync or payment execution, optional Tesseract requirement for scans, and SSO/PostgreSQL/object storage needed for production.
