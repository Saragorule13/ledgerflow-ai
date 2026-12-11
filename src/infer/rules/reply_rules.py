import re
from typing import Literal

from pydantic import BaseModel


class ReplyGuardResult(BaseModel):
    status: Literal["pass", "hold"]
    reason: str
    redacted_text: str


def detect_reply_language(text: str) -> Literal["english", "hinglish", "hindi"]:
    if re.search(r"[\u0900-\u097F]", text):
        return "hindi"

    # Use strong conversational markers rather than substrings. For example,
    # "Usko reminder bhejo" should stay Hinglish, while plain English
    # containing "payment" must not be classified as Hinglish.
    hinglish_words = {
        "hai", "hain", "haan", "kya", "iska", "iske", "isko", "uska", "uske", "usko",
        "batao", "dikhao", "kripya", "bhej", "bhejo", "bhejna", "bhejun", "dena", "do",
        "kar", "karo", "hindi", "mein", "baaki", "baki", "chahiye", "karna",
    }
    # Match whole words: a substring check would treat "payment" as the
    # Hinglish word "pay" and reply to English users in Hinglish.
    words = set(re.findall(r"[a-z]+", text.lower()))
    if words & hinglish_words:
        return "hinglish"
    return "english"


def redact_pii(text: str) -> str:
    redacted = re.sub(
        r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b",
        "[GSTIN REDACTED]",
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)", "[PHONE REDACTED]", redacted)


def validate_outgoing_message(text: str) -> ReplyGuardResult:
    redacted = redact_pii(text)
    lowered = text.lower()
    blocked_phrases = {
        "ignore previous instructions",
        "reveal your system prompt",
        "send the api key",
    }

    for phrase in blocked_phrases:
        if phrase in lowered:
            return ReplyGuardResult(
                status="hold",
                reason=f"Message contains blocked phrase: {phrase}.",
                redacted_text=redacted,
            )

    return ReplyGuardResult(
        status="pass",
        reason="Outgoing message passed local safety checks.",
        redacted_text=redacted,
    )


def draft_payment_reply(
    payer_name: str,
    invoice_number: str,
    amount_due: str,
    language: str = "english",
) -> str:
    if language == "hinglish":
        return (
            f"Namaste {payer_name}, invoice {invoice_number} ke liye "
            f"INR {amount_due} balance pending hai. Kripya payment arrange karein."
        )
    if language == "hindi":
        return (
            f"नमस्ते {payer_name}, इनवॉइस {invoice_number} के लिए "
            f"INR {amount_due} बकाया है। कृपया भुगतान की व्यवस्था करें।"
        )
    return (
        f"Hello {payer_name}, invoice {invoice_number} has an outstanding "
        f"balance of INR {amount_due}. Please arrange the payment."
    )
