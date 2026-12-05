import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from infer.schemas.payment import PaymentRecord


class OpenInvoice(BaseModel):
    invoice_number: str = Field(min_length=1)
    supplier_name: str = Field(min_length=1)
    total_amount: Decimal = Field(ge=0)
    amount_paid: Decimal = Field(default=Decimal(0), ge=0)


class PaymentMatch(BaseModel):
    utr: str
    status: Literal["matched", "partial", "overpaid", "unmatched", "needs_clarification"]
    invoice_number: str | None = None
    invoice_total: Decimal | None = None
    amount_received: Decimal
    amount_due: Decimal | None = None
    reason: str


INVOICE_REFERENCE_PATTERN = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")


def _normalize(value: str) -> str:
    return " ".join(value.lower().replace("&", "and").split())


PAYER_SUGGESTION_THRESHOLD = 0.80


def referenced_invoice_numbers(payment: PaymentRecord) -> set[str]:
    text = f"{payment.utr} {payment.narration}".upper()
    return set(INVOICE_REFERENCE_PATTERN.findall(text))


_referenced_invoice_numbers = referenced_invoice_numbers


def _digits(value: str) -> str:
    return "".join(character for character in value if character.isdigit())


def _payment_status(amount_received: Decimal, invoice: OpenInvoice) -> tuple[str, Decimal, str]:
    amount_due = max(invoice.total_amount - invoice.amount_paid - amount_received, Decimal(0))
    total_after_payment = invoice.amount_paid + amount_received

    if total_after_payment == invoice.total_amount:
        return "matched", amount_due, "Payment fully settles the invoice."
    if total_after_payment < invoice.total_amount:
        return "partial", amount_due, "Payment is less than the invoice balance."
    return "overpaid", amount_due, "Payment exceeds the invoice balance; excess must be reconciled."


def match_payment(
    payment: PaymentRecord,
    open_invoices: list[OpenInvoice],
    extra_references: set[str] | None = None,
    payer_similarity=None,
) -> PaymentMatch:
    """Match one payment to an open invoice.

    ``extra_references`` are invoice references found by SIE entity
    extraction. An exact invoice number is trusted like a regex match; a
    number that only matches the digits of an invoice (e.g. "1042" for
    "INV-1042") is surfaced for clarification. ``payer_similarity`` (embedding
    scores) can likewise only suggest, never auto-match.
    """
    references = _referenced_invoice_numbers(payment) | {
        reference.upper() for reference in (extra_references or set())
    }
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

    digit_references = {_digits(reference) for reference in (extra_references or set()) if _digits(reference)}
    by_digits = [invoice for invoice in open_invoices if _digits(invoice.invoice_number) in digit_references]
    if len(by_digits) == 1:
        return PaymentMatch(
            utr=payment.utr,
            status="needs_clarification",
            amount_received=payment.amount,
            reason=(
                f"The narration mentions a reference that may be invoice "
                f"{by_digits[0].invoice_number} (found by SIE entity extraction). Confirm before matching."
            ),
        )

    if payer_similarity is not None and open_invoices:
        suppliers = sorted({invoice.supplier_name for invoice in open_invoices})
        scores = payer_similarity(payment.payer_name, suppliers) or {}
        if scores:
            supplier, score = max(scores.items(), key=lambda pair: pair[1])
            if score >= PAYER_SUGGESTION_THRESHOLD:
                return PaymentMatch(
                    utr=payment.utr,
                    status="needs_clarification",
                    amount_received=payment.amount,
                    reason=(
                        f"Payer '{payment.payer_name}' looks like '{supplier}' "
                        f"(similarity {score:.2f}). Confirm which invoice this pays."
                    ),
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
    extra_references: dict[str, set[str]] | None = None,
    payer_similarity=None,
) -> list[PaymentMatch]:
    matches = []
    for payment in payments:
        match = match_payment(
            payment,
            open_invoices,
            extra_references=(extra_references or {}).get(payment.utr),
            payer_similarity=payer_similarity,
        )
        matches.append(match)
        if match.invoice_number and match.status in {"matched", "partial", "overpaid"}:
            for invoice in open_invoices:
                if invoice.invoice_number == match.invoice_number:
                    invoice.amount_paid += payment.amount
                    break
    return matches
