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
        Decimal(0),
    )

    discount = invoice.discount_amount
    freight = invoice.freight_amount
    other_charges = invoice.other_charges_amount
    cess = invoice.cess_amount

    if discount > calculated_subtotal + TOLERANCE:
        return RuleResult(
            rule_name="invoice_totals",
            status="hold",
            reason=(
                f"Discount {discount} exceeds the calculated subtotal "
                f"{calculated_subtotal}."
            ),
        )

    # A discount reduces the taxable value, so spread it across the lines
    # before calculating GST; the last line absorbs the rounding remainder.
    calculated_tax = Decimal(0)
    discount_remaining = discount
    for index, item in enumerate(invoice.line_items):
        gross = item.quantity * item.unit_price
        if index == len(invoice.line_items) - 1:
            line_discount = min(discount_remaining, gross)
        elif calculated_subtotal:
            line_discount = discount * gross / calculated_subtotal
        else:
            line_discount = Decimal(0)
        discount_remaining -= line_discount
        taxable = gross - line_discount
        calculated_tax += taxable * item.tax_rate / Decimal(100)

    calculated_total = (
        calculated_subtotal
        - discount
        + freight
        + other_charges
        + calculated_tax
        + cess
    )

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
                f"discount={discount}, freight={freight}, "
                f"other_charges={other_charges}, tax={calculated_tax}, "
                f"cess={cess}, total={calculated_total}."
            ),
        )

    return RuleResult(
        rule_name="invoice_totals",
        status="pass",
        reason="Line items, discounts, charges, tax, subtotal, and total reconcile.",
    )