from datetime import date
from decimal import Decimal

from infer.schemas.invoice import InvoiceCandidate, LineItem, NormalizedInput


def extract_invoice(normalized_input: NormalizedInput) -> InvoiceCandidate:
    return InvoiceCandidate(
        supplier_name="Sharma Traders & Co.",
        supplier_gstin="27AAAAA0000A1Z5",
        invoice_number="DEMO-001",
        invoice_date=date(2026, 12, 1),
        currency="INR",
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        line_items=[
            LineItem(
                description="Office stationery bundle",
                quantity=Decimal("2"),
                unit_price=Decimal("500.00"),
                tax_rate=Decimal("18"),
                hsn_code="4820",
                confidence=0.98,
            )
        ],
        confidence=0.98,
        source="fake_fixture",
    )