import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from infer.schemas.payment import PaymentRecord


class OpenInvoice(BaseModel):
    invoice_number: str = Field(min_length=1)
    supplier_name: str = Field(min_length=1)
    total_amount: Decimal = Field(ge=0)
    amount_paid: Decimal = Field(default=Decimal("0"), ge=0)


class PaymentMatch(BaseModel):
    utr: str
    status: Literal["matched", "partial", "unmatched", "needs_clarification"]
    invoice_number: str | None = None
    invoice_total: Decimal | None = None
    amount_received: Decimal
    amount_due: Decimal | None = None
    reason: str


INVOICE_REFERENCE_PATTERN = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")


def _normalize(value: str) -> str:
    return " ".join(value.lower().replace("&", "and").split())


def _referenced_invoice_numbers(payment: PaymentRecord) -> set[str]:
    text = f"{payment.utr} {payment.narration}".upper()
    return set(INVOICE_REFERENCE_PATTERN.findall(text))


def _payment_status(amount_received: Decimal, invoice: OpenInvoice) -> tuple[str, Decimal, str]:
    amount_due = max(invoice.total_amount - invoice.amount_paid - amount_received, Decimal("0"))
    total_after_payment = invoice.amount_paid + amount_received

    if total_after_payment == invoice.total_amount:
        return "matched", amount_due, "Payment fully settles the invoice."
    if total_after_payment < invoice.total_amount:
        return "partial", amount_due, "Payment is less than the invoice balance."
    return "matched", amount_due, "Payment settles the invoice with an excess amount."


def match_payment(
    payment: PaymentRecord,
    open_invoices: list[OpenInvoice],
) -> PaymentMatch:
    references = _referenced_invoice_numbers(payment)
    referenced = [
        invoice
        for invoice in open_invoices
        if invoice.invoice_number.upper() in references
    ]

    if len(referenced) == 1:
        invoice = referenced[0]
        status, amount_due, reason = _payment_status(payment.amount, invoice)
        return PaymentMatch(
            utr=payment.utr,
            status=status,
            invoice_number=invoice.invoice_number,
            invoice_total=invoice.total_amount,
            amount_received=payment.amount,
            amount_due=amount_due,
            reason=f"Matched by invoice reference. {reason}",
        )

    payer = _normalize(payment.payer_name)
    payer_matches = [
        invoice
        for invoice in open_invoices
        if _normalize(invoice.supplier_name) == payer
    ]

    if len(payer_matches) > 1:
        return PaymentMatch(
            utr=payment.utr,
            status="needs_clarification",
            amount_received=payment.amount,
            reason="Multiple open invoices match the payer name.",
        )

    if len(payer_matches) == 1:
        invoice = payer_matches[0]
        status, amount_due, reason = _payment_status(payment.amount, invoice)
        return PaymentMatch(
            utr=payment.utr,
            status=status,
            invoice_number=invoice.invoice_number,
            invoice_total=invoice.total_amount,
            amount_received=payment.amount,
            amount_due=amount_due,
            reason=f"Matched by payer name. {reason}",
        )

    return PaymentMatch(
        utr=payment.utr,
        status="unmatched",
        amount_received=payment.amount,
        reason="No open invoice matched the payment reference or payer.",
    )


def match_payments(
    payments: list[PaymentRecord],
    open_invoices: list[OpenInvoice],
) -> list[PaymentMatch]:
    return [match_payment(payment, open_invoices) for payment in payments]
