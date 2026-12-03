# Business rules

## Outcomes

- **Approved**: required fields exist; vendor is known and approved; a purchase order is verified; no duplicate exists; currency and financial checks pass.
- **Needs review**: required information is absent, PO selection is missing/ambiguous, extraction confidence is low, or amounts/currency/line calculations need investigation.
- **Rejected**: a duplicate, unknown vendor, unapproved vendor, or vendor tax-ID mismatch is a configured policy violation.

An automatic approval means the invoice passed this demo's configured intake controls; it is not a payment instruction. Human decisions are possible only from the review queue and require a comment.

## Extraction and normalization

- Original values, source snippets, field confidence, and extraction method are kept in `extracted_data`.
- Normalized vendor names remove case and punctuation; invoice numbers are uppercased and punctuation-stripped; dates are stored as ISO dates when recognized; currency codes are uppercased.
- Missing and unparseable values remain absent. Local extraction uses labeled fields; uncertain layouts should be reviewed.
- OpenAI can emit structured candidates, but Pydantic validates the shape. API keys are read from environment variables.

## Vendor and PO

- Vendor lookup uses normalized exact name. If both invoice and master have tax IDs, mismatch is rejected.
- PO number is matched exactly first. If it is absent, a unique open PO belonging to the verified vendor and matching currency is a cautious candidate. Multiple candidates or no match go to review.
- The matched PO must belong to the verified vendor and use the same currency.
- Previously approved invoice totals are subtracted from the PO's authorized amount before comparing a new invoice.

## Duplicate detection

- Exact SHA-256 match identifies the same bytes.
- Verified vendor ID + normalized invoice number identifies a repeated business invoice even when layout/bytes differ.
- No amount/date-only duplicate heuristic is used, avoiding unrelated invoice false positives.
- A duplicate is rejected and references the previously stored invoice ID.

## Deterministic financial checks

- `subtotal + tax ≈ total` within USD-equivalent two-cent precision.
- For line items with quantity, unit price, and amount: `quantity × unit_price ≈ amount` within two cents.
- Invoice currency must equal PO currency.
- Invoice total must not exceed remaining PO balance plus `MONETARY_TOLERANCE` (default 5.00 in the PO's currency).
- Missing values make a check unavailable and route the invoice to review; no amount is inferred by the model.

## Human review and audit

Manual decisions require `approved` or `rejected` plus a comment of at least three characters. The current review status, actor label, comment, timestamp, and `HUMAN_OVERRIDE` rule are saved. This demo uses a local reviewer label rather than an identity provider; production access must be protected by SSO/RBAC.
