from datetime import date
from decimal import Decimal

from infer.rules.payment_matching import OpenInvoice, match_payments
from infer.schemas.payment import PaymentRecord


def payment(*, payer_name: str, amount: str, narration: str, utr: str) -> PaymentRecord:
    return PaymentRecord(
        transaction_date=date(2026, 12, 3),
        utr=utr,
        payer_name=payer_name,
        amount=Decimal(amount),
        narration=narration,
    )


def open_invoice(
    invoice_number: str = "DEMO-001",
    supplier_name: str = "Sharma Traders & Co.",
    total_amount: str = "1180.00",
) -> OpenInvoice:
    return OpenInvoice(
        invoice_number=invoice_number,
        supplier_name=supplier_name,
        total_amount=Decimal(total_amount),
    )


def test_partial_payment_matches_by_invoice_reference():
    result = match_payments(
        [
            payment(
                payer_name="Sharma Traders & Co.",
                amount="500.00",
                narration="Payment for invoice DEMO-001",
                utr="UPI-DEMO-001",
            )
        ],
        [open_invoice()],
    )[0]

    assert result.status == "partial"
    assert result.invoice_number == "DEMO-001"
    assert result.amount_due == Decimal("680.00")


def test_full_payment_matches_by_payer_name():
    result = match_payments(
        [
            payment(
                payer_name="Sharma Traders & Co.",
                amount="1180.00",
                narration="Invoice settlement",
                utr="UPI-DEMO-003",
            )
        ],
        [open_invoice()],
    )[0]

    assert result.status == "matched"
    assert result.amount_due == Decimal(0)


def test_unknown_payment_is_unmatched():
    result = match_payments(
        [
            payment(
                payer_name="Unknown Customer",
                amount="750.00",
                narration="Payment received",
                utr="UPI-DEMO-002",
            )
        ],
        [open_invoice()],
    )[0]

    assert result.status == "unmatched"
    assert result.invoice_number is None


def test_ambiguous_payer_requires_clarification():
    result = match_payments(
        [
            payment(
                payer_name="Sharma Traders & Co.",
                amount="500.00",
                narration="Payment received",
                utr="UPI-DEMO-004",
            )
        ],
        [
            open_invoice("DEMO-001"),
            open_invoice("DEMO-002"),
        ],
    )[0]

    assert result.status == "needs_clarification"


def test_overpayment_is_explicitly_flagged():
    result = match_payments(
        [payment(payer_name="Sharma Traders & Co.", amount="1300.00", narration="Invoice settlement DEMO-001", utr="UPI-DEMO-005")],
        [open_invoice()],
    )[0]

    assert result.status == "overpaid"
    assert result.amount_due == Decimal(0)
    assert "exceeds" in result.reason


def test_multiple_payments_use_cumulative_balance():
    results = match_payments(
        [
            payment(payer_name="Sharma Traders & Co.", amount="500.00", narration="Payment for invoice DEMO-001", utr="UPI-DEMO-006"),
            payment(payer_name="Sharma Traders & Co.", amount="680.00", narration="Payment for invoice DEMO-001", utr="UPI-DEMO-007"),
        ],
        [open_invoice()],
    )

    assert results[0].status == "partial"
    assert results[0].amount_due == Decimal("680.00")
    assert results[1].status == "matched"
    assert results[1].amount_due == Decimal(0)
