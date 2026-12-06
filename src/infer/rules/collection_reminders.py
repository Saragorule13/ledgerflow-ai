"""Collection reminders: how much is still owed, and the reminder text.

Pure functions; the amounts come from the ledger and recorded payments.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

CENT = Decimal("0.01")


@dataclass(frozen=True)
class CollectionDecision:
    outcome: Literal["remind", "paid", "overpaid"]
    invoice_total: Decimal
    amount_received: Decimal
    amount_due: Decimal


def decide_collection(invoice_total: Decimal, amount_received: Decimal) -> CollectionDecision:
    """No payment: remind for the full total. Partial: total minus received. Paid: no reminder."""
    total = invoice_total.quantize(CENT, rounding=ROUND_HALF_UP)
    received = max(amount_received, Decimal(0)).quantize(CENT, rounding=ROUND_HALF_UP)
    due = total - received
    if due > 0:
        return CollectionDecision("remind", total, received, due)
    return CollectionDecision("paid" if due == 0 else "overpaid", total, received, Decimal("0.00"))


def format_rupees(amount: Decimal) -> str:
    """₹11,800 for whole rupees, ₹11,800.50 otherwise, with Indian digit grouping."""
    value = amount.quantize(CENT, rounding=ROUND_HALF_UP)
    whole, fraction = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    sign = "-" if value < 0 else ""
    return f"{sign}₹{whole}" if fraction == "00" else f"{sign}₹{whole}.{fraction}"


def build_collection_message(
    payer_name: str,
    invoice_number: str,
    decision: CollectionDecision,
    language: str = "english",
    translator=None,
) -> str:
    """The text the payer receives. Numbers always come from ``decision``."""
    due = f"INR {decision.amount_due:.2f}"
    received = f"INR {decision.amount_received:.2f}"
    language = (language or "english").lower()
    partial = decision.amount_received > 0

    if language == "hinglish":
        if partial:
            return (
                f"Namaste {payer_name}, invoice {invoice_number} ke against {received} mil gaya hai. "
                f"Baaki {due} pending hai. Kripya payment arrange karein."
            )
        return f"Namaste {payer_name}, invoice {invoice_number} ka {due} payment pending hai. Kripya payment arrange karein."
    if language == "hindi":
        if partial:
            return (
                f"नमस्ते {payer_name}, इनवॉइस {invoice_number} के लिए {received} प्राप्त हुए हैं। "
                f"शेष राशि {due} है। कृपया भुगतान की व्यवस्था करें।"
            )
        return f"नमस्ते {payer_name}, इनवॉइस {invoice_number} का {due} भुगतान बकाया है। कृपया भुगतान की व्यवस्था करें।"

    if partial:
        english = (
            f"Hello {payer_name}, we received {received} against invoice {invoice_number}. "
            f"The remaining balance is {due}. Please arrange the balance payment."
        )
    else:
        english = f"Hello {payer_name}, invoice {invoice_number} for {due} is due. Please arrange the payment."
    if language != "english" and translator is not None:
        translated = translator(english, language)
        if translated:
            return translated
    return english
