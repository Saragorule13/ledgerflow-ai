from decimal import Decimal
from pathlib import Path

import pytest

from infer.adapters.payment_csv import (
    PaymentCsvValidationError,
    parse_payment_csv,
)


FIXTURE = Path(__file__).parent / "fixtures" / "demo_payments.csv"


def test_parses_demo_payment_csv():
    records = parse_payment_csv(FIXTURE.read_bytes())

    assert len(records) == 2
    assert records[0].utr == "UPI-DEMO-001"
    assert records[0].payer_name == "Sharma Traders & Co."
    assert records[0].amount == Decimal("500.00")
    assert records[1].narration == "Payment received"


def test_rejects_csv_with_missing_columns():
    content = b"transaction_date,utr,amount\n2026-12-03,UPI-1,500.00\n"

    with pytest.raises(PaymentCsvValidationError, match="missing required columns"):
        parse_payment_csv(content)


def test_rejects_invalid_payment_row():
    content = (
        b"transaction_date,utr,payer_name,amount,narration\n"
        b"2026-12-03,UPI-1,Vendor,not-a-number,Payment\n"
    )

    with pytest.raises(PaymentCsvValidationError, match="Invalid payment row"):
        parse_payment_csv(content)
