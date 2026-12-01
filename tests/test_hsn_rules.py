from decimal import Decimal

from infer.rules.hsn_rules import validate_invoice_hsn
from infer.schemas.invoice import InvoiceCandidate, LineItem


def make_invoice(
    hsn_code: str | None,
    tax_rate: str,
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
                tax_rate=Decimal(tax_rate),
                hsn_code=hsn_code,
                confidence=0.95,
            )
        ],
        confidence=0.95,
        source="sie",
    )


def test_valid_hsn_and_tax_rate_pass():
    result = validate_invoice_hsn(
        make_invoice("4820", "18")
    )

    assert result.status == "pass"


def test_missing_hsn_is_held():
    result = validate_invoice_hsn(
        make_invoice(None, "18")
    )

    assert result.status == "hold"
    assert "Missing HSN" in result.reason


def test_unknown_hsn_is_held():
    result = validate_invoice_hsn(
        make_invoice("9999", "18")
    )

    assert result.status == "hold"
    assert "not present" in result.reason


def test_wrong_tax_rate_is_held():
    result = validate_invoice_hsn(
        make_invoice("4820", "5")
    )

    assert result.status == "hold"
    assert "not allowed" in result.reason