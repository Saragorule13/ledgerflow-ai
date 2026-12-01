from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from infer.schemas.invoice import InvoiceCandidate


class RuleResult(BaseModel):
    rule_name: str
    status: Literal["pass", "hold"]
    reason: str


TOLERANCE = Decimal("0.01")


def validate_invoice_totals(
    invoice: InvoiceCandidate,
) -> RuleResult:
    if not invoice.line_items:
        return RuleResult(
            rule_name="invoice_totals",
            status="hold",
            reason="Invoice has no line items to verify.",
        )

    calculated_subtotal = sum(
        (
            item.quantity * item.unit_price
            for item in invoice.line_items
        ),
        Decimal("0"),
    )

    calculated_tax = sum(
        (
            item.quantity
            * item.unit_price
            * item.tax_rate
            / Decimal("100")
            for item in invoice.line_items
        ),
        Decimal("0"),
    )

    calculated_total = calculated_subtotal + calculated_tax

    subtotal_difference = abs(
        calculated_subtotal - invoice.subtotal
    )
    tax_difference = abs(
        calculated_tax - invoice.tax_amount
    )
    total_difference = abs(
        calculated_total - invoice.total_amount
    )

    if (
        subtotal_difference > TOLERANCE
        or tax_difference > TOLERANCE
        or total_difference > TOLERANCE
    ):
        return RuleResult(
            rule_name="invoice_totals",
            status="hold",
            reason=(
                "Invoice totals do not reconcile. "
                f"Calculated subtotal={calculated_subtotal}, "
                f"tax={calculated_tax}, "
                f"total={calculated_total}."
            ),
        )

    return RuleResult(
        rule_name="invoice_totals",
        status="pass",
        reason="Line items, tax, subtotal, and total reconcile.",
    )