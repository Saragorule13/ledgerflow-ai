from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class PaymentRecord(BaseModel):
    transaction_date: date
    utr: str = Field(min_length=1)
    payer_name: str = Field(min_length=1)
    amount: Decimal = Field(gt=0)
    narration: str = ""
