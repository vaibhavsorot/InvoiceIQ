# Testing

## Automated checks

Run from `backend/` after installing requirements:

```bash
pytest -q
```

The suite covers:

- Labeled PDF field parsing, line-item capture, missing values, and normalization.
- Actual PDF sample upload and extraction, vendor lookup, PO matching, duplicate matching, and the approved/review/rejected outcomes.
- Deterministic subtotal/tax and remaining-PO checks.
- Manual review comment, status update, and audit log.
- File-type and malformed-PDF errors, unknown-resource errors, and database persistence/dashboard values.

Build the browser application from `frontend/`:

```bash
npm run build
```

The build runs TypeScript checking before Vite bundling.

## Live test checklist

1. Start the API and browser app as in README.
2. Upload **Clean invoice**. Observe actual backend stage events and an approved detail page.
3. Upload **Duplicate invoice**. It has a different layout and PDF bytes but repeats the vendor/invoice number; it should be rejected.
4. Upload **Amount mismatch**. Confirm the remaining PO balance and overage are shown; it should be in review.
5. Upload **Missing information**. Confirm invoice number is still blank and normalization flags it.
6. Upload **Unapproved vendor**. Confirm rejection against the seeded vendor master.
7. In Review queue, record a decision and comment; confirm the invoice leaves the queue and the audit trail includes the override.
8. Return to Overview; counts/value should reflect records persisted in SQLite, including after an API restart.

## OCR check

PyMuPDF is installed with application requirements. For scanned PDFs, install Tesseract (`tesseract` executable on `PATH`) before starting the backend; the Docker image includes it. The pipeline event reports `tesseract_ocr` when it uses OCR. Without Tesseract, a no-text scan becomes a visible processing failure and is not sent through fabricated text.
