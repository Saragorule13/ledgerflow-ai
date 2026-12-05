from infer.rules.payment_matching import PaymentMatch


def _english(payer_name: str, match: PaymentMatch) -> str:
    return (
        f"Hello {payer_name}, we received INR {match.amount_received:.2f} "
        f"against invoice {match.invoice_number}. The remaining balance is "
        f"INR {match.amount_due:.2f}. Please arrange the balance payment."
    )


def _hinglish(payer_name: str, match: PaymentMatch) -> str:
    return (
        f"Namaste {payer_name}, invoice {match.invoice_number} ke against "
        f"INR {match.amount_received:.2f} mil gaya hai. Baaki balance "
        f"INR {match.amount_due:.2f} hai. Kripya payment arrange karein."
    )


def _hindi(payer_name: str, match: PaymentMatch) -> str:
    return (
        f"नमस्ते {payer_name}, इनवॉइस {match.invoice_number} के लिए "
        f"INR {match.amount_received:.2f} प्राप्त हुए हैं। शेष राशि "
        f"INR {match.amount_due:.2f} है। कृपया बकाया भुगतान की व्यवस्था करें।"
    )


def build_payment_reminder(
    payer_name: str,
    match: PaymentMatch,
    language: str = "english",
    translator=None,
) -> str | None:
    """Reminder text for a partial payment, in the party's language.

    English, Hinglish, and Hindi use fixed templates. Other Indian languages
    are translated from the English text by ``translator(text, language)``,
    which returns None (and English is used) if translation fails or changes
    a number.
    """
    if match.status != "partial" or not match.invoice_number or match.amount_due is None:
        return None

    language = (language or "english").lower()
    if language == "hinglish":
        return _hinglish(payer_name, match)

    if language == "hindi":
        return _hindi(payer_name, match)

    english = _english(payer_name, match)
    if language != "english" and translator is not None:
        translated = translator(english, language)
        if translated:
            return translated
    return english
