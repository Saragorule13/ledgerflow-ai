from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1)
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    tax_rate: Decimal = Field(ge=0, le=100)
    hsn_code: str | None = None
    confidence: float = Field(ge=0, le=1)


class NormalizedInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: Literal["photo", "pdf", "voice", "upi_csv"]
    filename: str
    mime_type: str
    storage_path: str
    sender_id: str | None = None
    received_at: datetime


class InvoiceCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_name: str = Field(min_length=1)
    supplier_gstin: str | None = None
    invoice_number: str = Field(min_length=1)
    invoice_date: date | None = None
    currency: str = "INR"
    subtotal: Decimal = Field(ge=0)
    discount_amount: Decimal = Field(default=Decimal(0), ge=0)
    freight_amount: Decimal = Field(default=Decimal(0), ge=0)
    other_charges_amount: Decimal = Field(default=Decimal(0), ge=0)
    cess_amount: Decimal = Field(default=Decimal(0), ge=0)
    tax_amount: Decimal = Field(ge=0)
    total_amount: Decimal = Field(ge=0)
    place_of_supply: str | None = None
    reverse_charge: bool = False
    line_items: list[LineItem] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    source: Literal["fake_fixture", "sie", "manual"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "approved",
        "rejected",
        "held",
        "needs_clarification",
    ]
    reasons: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    requires_approval: bool = True