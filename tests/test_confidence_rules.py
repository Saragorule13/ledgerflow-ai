from decimal import Decimal

from infer.rules.confidence_rules import (
    validate_extraction_confidence,
)
from infer.schemas.invoice import InvoiceCandidate, LineItem


def make_invoice(
    overall_confidence: float,
    line_confidence: float,
) -> InvoiceCandidate:
    return InvoiceCandidate(
        supplier_name="Sharma Traders & Co.",
        supplier_gstin="27AAAAA0000A1Z5",
        invoice_number="DEMO-001",
        currency="INR",
        subtotal=Decimal("1000"),
        tax_amount=Decimal("180"),
        total_amount=Decimal("1180"),
        line_items=[
            LineItem(
                description="Office stationery bundle",
                quantity=Decimal("2"),
                unit_price=Decimal("500"),
                tax_rate=Decimal("18"),
                hsn_code="4820",
                confidence=line_confidence,
            )
        ],
        confidence=overall_confidence,
        source="sie",
    )


def test_high_confidence_invoice_passes():
    invoice = make_invoice(
        overall_confidence=0.95,
        line_confidence=0.90,
    )

    result = validate_extraction_confidence(invoice)

    assert result.status == "pass"


def test_low_overall_confidence_is_held():
    invoice = make_invoice(
        overall_confidence=0.70,
        line_confidence=0.95,
    )

    result = validate_extraction_confidence(invoice)

    assert result.status == "hold"
    assert "Overall extraction confidence" in result.reason


def test_low_line_item_confidence_is_held():
    invoice = make_invoice(
        overall_confidence=0.95,
        line_confidence=0.60,
    )

    result = validate_extraction_confidence(invoice)

    assert result.status == "hold"
    assert "line item" in result.reason