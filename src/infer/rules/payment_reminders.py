from decimal import Decimal

from infer.rules.payment_matching import PaymentMatch


def build_payment_reminder(
    payer_name: str,
    match: PaymentMatch,
) -> str | None:
    if match.status != "partial" or not match.invoice_number or match.amount_due is None:
        return None

    return (
        f"Hello {payer_name}, we received INR {match.amount_received:.2f} "
        f"against invoice {match.invoice_number}. The remaining balance is "
        f"INR {match.amount_due:.2f}. Please arrange the balance payment."
    )
