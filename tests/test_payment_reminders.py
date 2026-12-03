from decimal import Decimal

from infer.rules.payment_matching import PaymentMatch
from infer.rules.payment_reminders import build_payment_reminder


def test_builds_partial_payment_reminder():
    match = PaymentMatch(
        utr="UPI-DEMO-001",
        status="partial",
        invoice_number="DEMO-001",
        invoice_total=Decimal("1180.00"),
        amount_received=Decimal("500.00"),
        amount_due=Decimal("680.00"),
        reason="Matched by invoice reference.",
    )

    reminder = build_payment_reminder("Sharma Traders & Co.", match)

    assert reminder is not None
    assert "DEMO-001" in reminder
    assert "INR 680.00" in reminder


def test_does_not_build_reminder_for_unmatched_payment():
    match = PaymentMatch(
        utr="UPI-DEMO-002",
        status="unmatched",
        amount_received=Decimal("750.00"),
        reason="No match.",
    )

    assert build_payment_reminder("Unknown Customer", match) is None
