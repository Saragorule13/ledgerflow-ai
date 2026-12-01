from decimal import Decimal

from infer.rules.invoice_rules import validate_invoice_totals
from infer.schemas.invoice import InvoiceCandidate, LineItem


def make_invoice(
    subtotal: str,
    tax_amount: str,
    total_amount: str,
) -> InvoiceCandidate:
    return InvoiceCandidate(
        supplier_name="Sharma Traders & Co.",
        supplier_gstin="27AAAAA0000A1Z5",
        invoice_number="DEMO-001",
        currency="INR",
        subtotal=Decimal(subtotal),
        tax_amount=Decimal(tax_amount),
        total_amount=Decimal(total_amount),
        line_items=[
            LineItem(
                description="Office stationery bundle",
                quantity=Decimal("2"),
                unit_price=Decimal("500"),
                tax_rate=Decimal("18"),
                hsn_code="4820",
                confidence=Decimal("0.95"),
            )
        ],
        confidence=Decimal("0.95"),
        source="sie",
    )


def test_valid_invoice_totals_pass():
    invoice = make_invoice(
        subtotal="1000",
        tax_amount="180",
        total_amount="1180",
    )

    result = validate_invoice_totals(invoice)

    assert result.status == "pass"
    assert "reconcile" in result.reason


def test_invalid_invoice_totals_are_held():
    invoice = make_invoice(
        subtotal="1000",
        tax_amount="100",
        total_amount="1100",
    )

    result = validate_invoice_totals(invoice)

    assert result.status == "hold"
    assert "do not reconcile" in result.reason