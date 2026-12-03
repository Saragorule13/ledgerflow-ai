from datetime import date
from decimal import Decimal

from infer.rules.duplicate_rules import ExistingInvoice, validate_duplicate_invoice
from infer.schemas.invoice import InvoiceCandidate


def make_invoice() -> InvoiceCandidate:
    return InvoiceCandidate(
        supplier_name="Sharma Traders & Co.",
        supplier_gstin="27AAAAA0000A1Z5",
        invoice_number="DEMO-001",
        invoice_date=date(2026, 12, 1),
        currency="INR",
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        confidence=0.95,
        source="sie",
    )


def test_duplicate_supplier_and_invoice_number_are_held():
    result = validate_duplicate_invoice(
        make_invoice(),
        [
            ExistingInvoice(
                supplier_name="Sharma Traders & Co.",
                invoice_number="DEMO-001",
            )
        ],
    )

    assert result.status == "hold"
    assert "already exists" in result.reason


def test_different_invoice_number_passes():
    result = validate_duplicate_invoice(
        make_invoice(),
        [
            ExistingInvoice(
                supplier_name="Sharma Traders & Co.",
                invoice_number="DEMO-002",
            )
        ],
    )

    assert result.status == "pass"
