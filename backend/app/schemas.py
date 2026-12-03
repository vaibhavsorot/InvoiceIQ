from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field


class ExtractedLine(BaseModel):
    description: str
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None


class FieldConfidence(BaseModel):
    vendor_name: float = 0.0
    vendor_tax_id: float = 0.0
    invoice_number: float = 0.0
    invoice_date: float = 0.0
    due_date: float = 0.0
    po_number: float = 0.0
    currency: float = 0.0
    subtotal: float = 0.0
    tax_amount: float = 0.0
    tax_rate: float = 0.0
    total: float = 0.0


class SourceSnippets(BaseModel):
    vendor_name: str | None = None
    vendor_tax_id: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    po_number: str | None = None
    currency: str | None = None
    subtotal: str | None = None
    tax_amount: str | None = None
    tax_rate: str | None = None
    total: str | None = None


class ExtractedInvoice(BaseModel):
    vendor_name: str | None = None
    vendor_tax_id: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    po_number: str | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    tax_rate: float | None = None
    total: Decimal | None = None
    line_items: list[ExtractedLine] = Field(default_factory=list)
    field_confidence: FieldConfidence = Field(default_factory=FieldConfidence)
    source_snippets: SourceSnippets = Field(default_factory=SourceSnippets)


class ReviewRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    comment: str = Field(min_length=3, max_length=2000)


class InvoiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    processing_id: str
    vendor_name: str | None
    invoice_number: str | None
    invoice_date: str | None
    currency: str | None
    total: Decimal | None
    po_number: str | None
    status: str
    created_at: datetime
