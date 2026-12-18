"""Deterministic answers for the dashboard chat simulator.

Numbers in these replies come straight from database rows. No model is asked
to calculate or rephrase amounts, so the reply cannot drift from the ledger.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

from infer.adapters.sie_responder import generate_invoice_reply
from infer.adapters.sie_translate import translate as translate_text
from infer.reports import generate_vendor_report, parse_report_period, report_text

ChatIntent = Literal[
    "payment_reminder",
    "vendor_report",
    "period_report",
    "mark_paid",
    "unmatched_payments",
    "payment_status",
    "explain_invoice",
    "today_activity",
]

PASSING_RULE_STATUSES = {"pass", "matched"}

RULE_LABELS = {
    "invoice_totals": "Invoice totals",
    "extraction_confidence": "Extraction confidence",
    "hsn_validation": "HSN validation",
    "hsn_prediction": "HSN match",
    "gstin_format": "GSTIN format",
    "gstr_2b_presence": "GSTR-2B presence",
    "blocked_category": "Blocked category",
    "duplicate_invoice": "Duplicate check",
}


def detect_chat_intent(normalized: str) -> ChatIntent | None:
    """Map a casefolded message to a data-backed intent, if any."""
    # Checked first: "report this month" is a period report, not a vendor issue.
    if parse_report_period(normalized) is not None:
        return "period_report"
    # Checked first: "send a payment reminder" must not read as a status question.
    if any(word in normalized for word in ("remind", "yaad dila", "follow up", "follow-up", "chase", "tagada")):
        return "payment_reminder"
    if any(
        phrase in normalized
        for phrase in (
            "report this",
            "report the issue",
            "report issue",
            "tell the vendor",
            "tell the supplier",
            "notify the vendor",
            "notify the supplier",
            "inform the vendor",
            "inform the supplier",
            "send this to the vendor",
            "send this to the supplier",
            "unko report",
            "unko bata",
            "vendor ko bata",
            "supplier ko bata",
            "vendor ko message",
            "supplier ko message",
            "ye issue unko",
        )
    ):
        return "vendor_report"
    if "unmatched" in normalized or "match nahi" in normalized or "not matched" in normalized:
        return "unmatched_payments"
    if any(
        phrase in normalized
        for phrase in (
            "mark paid",
            "mark as paid",
            "mark this paid",
            "mark invoice paid",
            "paid invoice",
            "paid bill",
            "payment made",
            "paid to supplier",
            "pay ho gaya",
            "payment ho gaya",
            "bhej diya",
            "de diya",
            "settle invoice",
            "settle bill",
            "pay kar diya",
            "clear kar diya",
            "vendor payment",
            "record payment",
            "record a payment",
            "record vendor payment",
            "log payment",
            "add payment",
            "pay vendor",
            "pay supplier",
            "payment record",
            "vendor ko payment",
            "payment karni hai",
            "payment karna hai",
        )
    ):
        return "mark_paid"
    if any(
        word in normalized
        for word in ("payment", "paid", "baki", "baaki", "balance", "bhugtan", "भुगतान")
    ):
        return "payment_status"
    if any(
        word in normalized
        for word in ("explain", "why", "kyun", "kyon", "samjhao", "issue", "problem", "reason", "error", "what happened", "held", "hold")
    ):
        return "explain_invoice"
    if any(word in normalized for word in ("today", "aaj", "activity")):
        return "today_activity"
    return None


def _decimal(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def format_inr(value) -> str:
    """Format an amount with Indian digit grouping, e.g. ₹11,800.00."""
    amount = _decimal(value)
    if amount is None:
        return "₹—"
    sign = "-" if amount < 0 else ""
    whole, fraction = f"{abs(amount):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}₹{whole}.{fraction}"


def rule_label(rule: dict) -> str:
    if "rule_name" in rule:
        return RULE_LABELS.get(rule["rule_name"], rule["rule_name"].replace("_", " "))
    return "Vendor match"


def failed_rules(rule_results: list[dict]) -> list[dict]:
    return [
        {"rule": rule_label(rule), "reason": rule.get("reason", "")}
        for rule in rule_results
        if rule.get("status") not in PASSING_RULE_STATUSES
    ]


_TRANSLATION_CACHE: dict[tuple[str, str], str] = {}


def _translated(text: str, language: str) -> str | None:
    """Translate an English template, caching successes.

    ``translate`` returns None when SIE is unavailable or when the translation
    changes a number, so callers can fall back to English. Failures are not
    cached, so a cold model can recover later in the session.
    """
    key = (language.lower(), text)
    if key in _TRANSLATION_CACHE:
        return _TRANSLATION_CACHE[key]
    translated = translate_text(text, language)
    if translated:
        _TRANSLATION_CACHE[key] = translated
    return translated


def _pick(language: str, english: str, hinglish: str, hindi: str) -> str:
    language = (language or "english").lower()
    if language == "hindi":
        return hindi
    if language == "hinglish":
        return hinglish
    if language != "english":
        translated = _translated(english, language)
        if translated:
            return translated
    return english


def localize(
    language: str,
    english: str,
    hinglish: str | None = None,
    hindi: str | None = None,
) -> str:
    """Localize a dynamic string built by a caller (English source)."""
    return _pick(language, english, hinglish or english, hindi or english)


def conversational_greeting(language: str) -> str:
    return _pick(
        language,
        "Hi! I’m LedgerFlow. Send an invoice, payment CSV, or ask about a pending payment. I’ll check the records and wait for your approval before sending or posting anything.",
        "Hi! Main LedgerFlow hoon. Invoice, payment CSV bhejo ya pending payment ke baare mein poochho. Main records check karke bataunga—send ya post karne se pehle aapki approval loonga.",
        "नमस्ते! मैं LedgerFlow हूँ। इनवॉइस या भुगतान CSV भेजें, या किसी लंबित भुगतान के बारे में पूछें। मैं रिकॉर्ड जाँचकर बताऊँगा और भेजने या पोस्ट करने से पहले आपकी मंज़ूरी लूँगा।",
    )


def conversational_help(language: str) -> str:
    return _pick(
        language,
        "I can help with:\n• invoice extraction and checks\n• payment matching and balances\n• reminders that wait for approval\n• TallyPrime exports and Zoho Books pushes\n• weekly, monthly, and yearly vendor reports\n• recording vendor payments (type Record payment)\n\nTry PENDING, STATUS, or send an invoice.",
        "Main help kar sakta hoon:\n• invoice details aur checks\n• payment matching aur baaki balance\n• approval ke baad reminders\n• TallyPrime export aur Zoho Books push\n• weekly, monthly aur yearly vendor reports\n• vendor payments record karna (Record payment likho)\n\nPENDING, STATUS likho ya invoice bhejo.",
        "मैं मदद कर सकता हूँ:\n• इनवॉइस विवरण और जाँच\n• भुगतान मिलान और बाकी राशि\n• मंज़ूरी के बाद रिमाइंडर\n• TallyPrime एक्सपोर्ट और Zoho Books पुश\n• साप्ताहिक, मासिक और वार्षिक वेंडर रिपोर्ट\n• वेंडर भुगतान दर्ज करना (Record payment लिखें)\n\nPENDING, STATUS लिखें या इनवॉइस भेजें।",
    )


def conversational_invoice_prompt(language: str) -> str:
    return _pick(
        language,
        "Send the invoice PDF or image here. I’ll extract the fields, run the checks, and put it in your approval queue.",
        "Invoice ka PDF ya photo yahin bhejo. Main details nikaal kar checks chalaunga aur approval queue mein rakhunga.",
        "इनवॉइस की PDF या फोटो यहाँ भेजें। मैं विवरण निकालकर जाँच करूँगा और उसे आपकी मंज़ूरी की सूची में रखूँगा।",
    )


def conversational_unknown(language: str) -> str:
    return _pick(
        language,
        "I’m here. You can send an invoice or payment CSV, ask what is still pending, check a supplier, or prepare a reminder. What would you like to do?",
        "Haan, main yahin hoon. Invoice ya payment CSV bhejo, pending amount poochho, supplier check karo, ya reminder prepare karwao. Kya karna hai?",
        "जी, मैं मदद के लिए यहाँ हूँ। इनवॉइस या भुगतान CSV भेजें, बकाया पूछें, सप्लायर जाँचें या रिमाइंडर तैयार करें। आप क्या करना चाहेंगे?",
    )


def conversational_pending(language: str, items: list[dict]) -> str:
    """Explain the review queue naturally while keeping records unchanged."""
    if not items:
        return _pick(
            language,
            "Your review queue is clear. Send an invoice image or PDF whenever you’re ready.",
            "Aapki review queue clear hai. Jab ready ho, invoice ka photo ya PDF bhej do.",
            "आपकी समीक्षा सूची खाली है। जब तैयार हों, इनवॉइस की फोटो या PDF भेजें।",
        )

    lines = "\n".join(
        f"• {item['invoice_number']} — {item['supplier']} — {format_inr(item['total_amount'])}"
        for item in items
    )
    header = _pick(
        language,
        "Here’s what is waiting for your review:",
        "Ye invoices aapke review ka wait kar rahe hain:",
        "ये इनवॉइस आपकी समीक्षा का इंतज़ार कर रहे हैं:",
    )
    footer = _pick(
        language,
        "Open the approval queue when you’re ready.",
        "Ready ho to approval queue khol lo.",
        "तैयार हों तो approval queue खोलें।",
    )
    return f"{header}\n{lines}\n{footer}"


def answer_supplier_context(context: dict, language: str) -> tuple[str, dict]:
    """Summarise a supplier from persisted invoice/payment records."""
    if context.get("ambiguous"):
        names = ", ".join(context.get("matches", [])[:3])
        reply = _pick(
            language,
            f"I found more than one supplier matching that name: {names}. Which supplier or GSTIN do you mean?",
            f"Is naam se ek se zyada suppliers mile: {names}. Kaunsa supplier ya GSTIN chahiye?",
            f"इस नाम से एक से अधिक सप्लायर मिले: {names}। आप किस सप्लायर या GSTIN की बात कर रहे हैं?",
        )
        return reply, context

    supplier = context.get("supplier_name") or "that supplier"
    invoices = context.get("invoices") or []
    if not invoices:
        reply = _pick(
            language,
            f"I remember {supplier}, but I couldn’t find any invoice history for them yet.",
            f"{supplier} yaad hai, lekin abhi unka koi invoice history nahi mila.",
            f"मुझे {supplier} याद है, लेकिन अभी उनका कोई इनवॉइस इतिहास नहीं मिला।",
        )
        return reply, context

    lines = []
    for invoice in invoices[:5]:
        status = str(invoice.get("status") or "unknown").replace("_", " ")
        due = invoice.get("amount_due")
        if due is not None:
            lines.append(f"• {invoice.get('invoice_number', 'Unknown')} — {status}, {format_inr(due)} due")
        else:
            lines.append(f"• {invoice.get('invoice_number', 'Unknown')} — {status}")
    header = _pick(
        language,
        f"I remember {supplier}. Here’s what I found in your records:",
        f"{supplier} yaad hai. Aapke records mein ye mila:",
        f"मुझे {supplier} याद है। आपके रिकॉर्ड में यह मिला:",
    )
    return "\n".join([header, *lines]), context


def answer_unmatched_payments(payments: list[dict], language: str) -> tuple[str, dict]:
    open_items = [
        payment
        for payment in payments
        if payment["match_status"] in {"unmatched", "needs_clarification"}
    ]
    if not open_items:
        reply = _pick(
            language,
            "Every recorded payment is matched to an invoice.",
            "Saare payments kisi invoice se match ho gaye hain.",
            "सभी भुगतान किसी न किसी इनवॉइस से मिल गए हैं।",
        )
        return reply, {"payments": []}

    lines = [
        f"• {format_inr(item['amount'])} from {item['payer_name']} ({item['utr']})"
        for item in open_items[:5]
    ]
    header = _pick(
        language,
        f"{len(open_items)} payment(s) need a match:",
        f"{len(open_items)} payment match nahi hue:",
        f"{len(open_items)} भुगतान किसी इनवॉइस से नहीं मिले:",
    )
    return "\n".join([header, *lines]), {"payments": open_items[:5]}


def answer_payment_status(
    invoice_number: str | None,
    invoice_total,
    payments: list[dict],
    pending_reminders: list[dict],
    language: str,
) -> tuple[str, dict]:
    if invoice_number is None:
        matched = [item for item in payments if item.get("matched_invoice_number")]
        if not matched:
            reply = _pick(
                language,
                "No payment has been matched to an invoice yet. Upload a payment CSV to start.",
                "Abhi tak koi payment kisi invoice se match nahi hua. Payment CSV upload karo.",
                "अभी तक कोई भुगतान किसी इनवॉइस से नहीं मिला है। भुगतान CSV अपलोड करें।",
            )
            return reply, {"invoice_number": None, "payments": []}
        invoice_number = matched[0]["matched_invoice_number"]

    related = [
        item
        for item in payments
        if (item.get("matched_invoice_number") or "").upper() == invoice_number.upper()
    ]
    total = _decimal(invoice_total)
    if total is None and related:
        total = _decimal(related[0].get("invoice_total"))

    if not related:
        reply = _pick(
            language,
            f"No payment has been matched against {invoice_number} yet.",
            f"{invoice_number} ke against abhi tak koi payment match nahi hua.",
            f"{invoice_number} के लिए अभी तक कोई भुगतान नहीं मिला है।",
        )
        return reply, {
            "invoice_number": invoice_number,
            "invoice_total": str(total) if total is not None else None,
            "amount_paid": "0.00",
            "amount_due": str(total) if total is not None else None,
            "excess": "0.00",
            "payments": [],
            "reminder": None,
        }

    paid = sum((_decimal(item["amount"]) or Decimal(0) for item in related), Decimal(0))
    due = max((total or Decimal(0)) - paid, Decimal(0)) if total is not None else None
    excess = max(paid - total, Decimal(0)) if total is not None else Decimal(0)
    reminder = next(
        (
            item
            for item in pending_reminders
            if (item.get("invoice_number") or "").upper() == invoice_number.upper()
        ),
        None,
    )

    if excess > 0:
        reply = _pick(
            language,
            f"{format_inr(paid)} was received against {invoice_number}, which is "
            f"{format_inr(excess)} more than the invoice total. This needs reconciliation.",
            f"{invoice_number} ke against {format_inr(paid)} aaya hai, jo invoice se "
            f"{format_inr(excess)} zyada hai. Isko reconcile karna padega.",
            f"{invoice_number} के लिए {format_inr(paid)} मिले हैं, जो इनवॉइस से "
            f"{format_inr(excess)} ज़्यादा है। इसका मिलान करना होगा।",
        )
    elif due is not None and due > 0:
        reply = _pick(
            language,
            f"Yes. {format_inr(paid)} has been matched against {invoice_number}. "
            f"{format_inr(due)} is still due.",
            f"Haan. {format_inr(paid)} ka payment match hua hai against {invoice_number}. "
            f"{format_inr(due)} remaining hai.",
            f"हाँ। {invoice_number} के लिए {format_inr(paid)} का भुगतान मिला है। "
            f"{format_inr(due)} बाकी है।",
        )
        if reminder is not None:
            reply += _pick(
                language,
                "\nA reminder is ready, but I need your approval before sending it.",
                "\nReminder ready hai, lekin bhejne se pehle aapka approval chahiye.",
                "\nरिमाइंडर तैयार है, भेजने से पहले आपकी मंज़ूरी चाहिए।",
            )
    else:
        reply = _pick(
            language,
            f"{invoice_number} is fully paid ({format_inr(paid)}).",
            f"{invoice_number} ka poora payment aa gaya hai ({format_inr(paid)}).",
            f"{invoice_number} का पूरा भुगतान हो गया है ({format_inr(paid)})।",
        )

    return reply, {
        "invoice_number": invoice_number,
        "invoice_total": str(total) if total is not None else None,
        "amount_paid": str(paid),
        "amount_due": str(due) if due is not None else None,
        "excess": str(excess),
        "payments": related,
        "reminder": reminder,
    }


def _rejection_reason(run: dict) -> str:
    """Why a run was rejected: the audit event first, then failed checks."""
    for event in run.get("audit_events") or []:
        if event.get("event_type") == "invoice_rejected":
            payload = event.get("payload") or {}
            reason = payload.get("reason")
            if reason == "operator_rejected":
                return "An operator rejected it after review."
            if reason:
                return str(reason)
    failures = failed_rules(run.get("rule_results") or [])
    if failures:
        return "The checks that failed were: " + "; ".join(
            f"{item['rule']}: {item['reason']}" for item in failures[:3]
        ) + "."
    return "The checks had passed; an operator chose not to post it."


def answer_explain_invoice(run: dict | None, language: str) -> tuple[str, dict]:
    if run is None:
        reply = _pick(
            language,
            "There is no held invoice right now.",
            "Abhi koi invoice hold par nahi hai.",
            "अभी कोई इनवॉइस रोका नहीं गया है।",
        )
        return reply, {"run_id": None}

    candidate = run.get("candidate") or {}
    invoice_number = candidate.get("invoice_number", "this invoice")
    supplier = candidate.get("supplier_name", "the supplier")
    failures = failed_rules(run.get("rule_results") or [])
    data = {
        "run_id": run["run_id"],
        "status": run["status"],
        "invoice_number": invoice_number,
        "supplier_name": supplier,
        "total_amount": candidate.get("total_amount"),
        "failed_rules": failures,
    }

    if run["status"] == "needs_approval":
        reply = _pick(
            language,
            f"{invoice_number} from {supplier} passed every check and is waiting for your approval.",
            f"{supplier} ka {invoice_number} saare checks pass kar chuka hai. Bas aapka approval chahiye.",
            f"{supplier} का {invoice_number} सभी जाँच पास कर चुका है और आपकी मंज़ूरी का इंतज़ार है।",
        )
        return reply, data

    if run["status"] == "rejected":
        reason = _rejection_reason(run)
        fallback = localize(
            language,
            f"{invoice_number} from {supplier} was rejected. {reason}\n"
            "The invoice was not posted to the ledger.",
            f"{invoice_number} ({supplier}) reject ho gaya. {reason}\n"
            "Invoice ledger mein post nahi hua.",
            f"{invoice_number} ({supplier}) अस्वीकृत हुआ। {reason}\n"
            "इनवॉइस लेजर में दर्ज नहीं हुआ।",
        )
        return generate_invoice_reply(
            {
                "event": "invoice_rejected_explanation",
                "invoice_number": invoice_number,
                "supplier_name": supplier,
                "status": "rejected",
                "reason": reason,
                "failed_rules": failures[:4],
            },
            language,
            fallback,
        ), data

    if not failures:
        status_text = run["status"].replace("_", " ")
        if run["status"] == "posted":
            fallback = localize(
                language,
                f"{invoice_number} from {supplier} is posted. No validation problem was found.",
                f"{invoice_number} ({supplier}) post ho gaya. Koi validation problem nahi mila.",
                f"{invoice_number} ({supplier}) दर्ज हो गया। कोई जाँच समस्या नहीं मिली।",
            )
        else:
            fallback = localize(
                language, f"{invoice_number} from {supplier} is {status_text}."
            )
        return generate_invoice_reply(
            {
                "event": "invoice_status",
                "invoice_number": invoice_number,
                "supplier_name": supplier,
                "status": run["status"],
            },
            language,
            fallback,
        ), data

    reasons = "\n".join(f"• {item['rule']}: {item['reason']}" for item in failures[:4])
    header = _pick(
        language,
        f"{invoice_number} from {supplier} is on hold because:",
        f"{supplier} ka {invoice_number} hold par hai kyunki:",
        f"{supplier} का {invoice_number} इन कारणों से रोका गया है:",
    )
    fallback = (
        f"{header}\n{reasons}\n"
        "I have not posted it to the ledger. Review the duplicate or validation issue, "
        "then approve it only if you have confirmed it is safe."
    )
    return generate_invoice_reply(
        {
            "event": "invoice_hold_explanation",
            "invoice_number": invoice_number,
            "supplier_name": supplier,
            "status": run["status"],
            "failed_rules": failures[:4],
            "next_action": "review the issue before approving",
        },
        language,
        fallback,
    ), data


def answer_period_report(period: str | None, language: str) -> tuple[str, dict]:
    """Owner-facing weekly/monthly/yearly vendor report."""
    report = generate_vendor_report(period or "monthly")
    return report_text(report, language), {"report": report}


def answer_vendor_report(run: dict | None, language: str) -> tuple[str, dict]:
    """Draft a factual discrepancy report for the mock vendor conversation.

    This is deliberately rule-backed: the vendor message may quote failed
    checks, but it must never invent a corrected amount or claim that the
    invoice was posted.
    """
    if run is None:
        return _pick(
            language,
            "I can report an invoice issue once an invoice is active in this chat. Please upload or open the held invoice first.",
            "Pehle is chat mein held invoice upload ya open karo, phir main issue vendor ko report kar dunga.",
            "पहले इस चैट में रोका गया इनवॉइस अपलोड या खोलें, फिर मैं सप्लायर को समस्या बता दूँगा।",
        ), {"outbound_message": None}

    candidate = run.get("candidate") or {}
    failures = failed_rules(run.get("rule_results") or [])
    supplier = str(candidate.get("supplier_name") or candidate.get("supplier") or "the supplier")
    invoice_number = str(candidate.get("invoice_number") or "this invoice")
    if not failures:
        return _pick(
            language,
            f"I couldn't find a failed check for {invoice_number}, so I haven't sent a report.",
            f"{invoice_number} ke liye koi failed check nahi mila, isliye report nahi bheji.",
            f"{invoice_number} के लिए कोई असफल जाँच नहीं मिली, इसलिए रिपोर्ट नहीं भेजी।",
        ), {"run_id": run.get("run_id"), "outbound_message": None}

    reasons = [item["reason"] for item in failures[:3] if item.get("reason")]
    issue_text = " ".join(reasons)
    message = _pick(
        language,
        f"Hello {supplier}, we found an issue in invoice {invoice_number}: {issue_text} Please verify the correct details and send a corrected invoice.",
        f"Namaste {supplier}, invoice {invoice_number} mein issue mila: {issue_text} Kripya sahi details verify karke corrected invoice bhej dijiye.",
        f"नमस्ते {supplier}, इनवॉइस {invoice_number} में समस्या मिली: {issue_text} कृपया सही विवरण जाँचकर संशोधित इनवॉइस भेजें।",
    )
    owner_reply = _pick(
        language,
        f"I reported the issue in {invoice_number} to {supplier}. The exact validation finding is now visible in the mock vendor chat. The invoice remains on hold; nothing was posted.",
        f"Maine {invoice_number} ka issue {supplier} ko report kar diya. Exact validation finding mock vendor chat mein dikh raha hai. Invoice hold par hi hai; kuch post nahi hua.",
        f"मैंने {invoice_number} की समस्या {supplier} को बता दी है। पूरी जाँच mock vendor chat में दिख रही है। इनवॉइस अभी भी रोका गया है; कुछ भी पोस्ट नहीं किया गया।",
    )
    return owner_reply, {
        "run_id": run.get("run_id"),
        "invoice_number": invoice_number,
        "supplier_name": supplier,
        "failed_rules": failures,
        "outbound_message": {
            "supplier": supplier,
            "invoice_number": invoice_number,
            "text": message,
        },
    }


def answer_today_activity(
    runs: list[dict],
    payments: list[dict],
    language: str,
    now: datetime | None = None,
) -> tuple[str, dict]:
    now = now or datetime.now(UTC)
    since = now - timedelta(hours=24)

    def recent(timestamp: str | None) -> bool:
        if not timestamp:
            return False
        return datetime.fromisoformat(timestamp) >= since

    recent_runs = [
        run
        for run in runs
        if run.get("status") != "archived" and recent(run.get("created_at"))
    ]
    recent_payments = [item for item in payments if recent(item.get("created_at"))]
    counts: dict[str, int] = {}
    for run in recent_runs:
        counts[run["status"]] = counts.get(run["status"], 0) + 1

    breakdown = ", ".join(
        f"{count} {status.replace('_', ' ')}" for status, count in sorted(counts.items())
    ) or "none"
    reply = _pick(
        language,
        f"In the last 24 hours: {len(recent_runs)} invoice(s) received ({breakdown}) "
        f"and {len(recent_payments)} payment(s) recorded.",
        f"Pichhle 24 ghante mein: {len(recent_runs)} invoice aaye ({breakdown}) "
        f"aur {len(recent_payments)} payment record hue.",
        f"पिछले 24 घंटों में: {len(recent_runs)} इनवॉइस आए ({breakdown}) "
        f"और {len(recent_payments)} भुगतान दर्ज हुए।",
    )
    return reply, {
        "invoices": len(recent_runs),
        "by_status": counts,
        "payments": len(recent_payments),
    }


def answer_collection_reminder(result: dict, language: str) -> tuple[str, dict]:
    """Reply for a reminder request, from prepare_collection_reminder's result."""
    from infer.rules.collection_reminders import format_rupees

    status = result.get("status")
    number = result.get("invoice_number", "this invoice")
    payer = result.get("payer_name", "the customer")
    due = format_rupees(Decimal(result.get("amount_due") or 0))
    received = format_rupees(Decimal(result.get("amount_received") or 0))
    total = format_rupees(Decimal(result.get("invoice_total") or 0))

    if status in {"draft_created", "existing_draft"}:
        reply = _pick(
            language,
            f"I can prepare a reminder for {payer} for {due} against invoice {number}. Shall I send it?",
            f"Main {payer} ko invoice {number} ke {due} ka reminder bhej sakta hoon. Bhej doon?",
            f"मैं {payer} को इनवॉइस {number} के {due} का रिमाइंडर भेज सकता हूँ। भेज दूँ?",
        )
        if Decimal(result.get("amount_received") or 0) > 0:
            reply += _pick(
                language,
                f"\n{received} of {total} has been received so far.",
                f"\nAb tak {total} mein se {received} mil chuka hai.",
                f"\nअब तक {total} में से {received} मिल चुके हैं।",
            )
        if status == "existing_draft":
            reply += _pick(language, "\nThis reminder was already drafted; I haven't created a second one.", "\nYe reminder pehle se draft hai; doosra nahi banaya.", "\nयह रिमाइंडर पहले से तैयार है; दूसरा नहीं बनाया।")
    elif status == "paid":
        reply = _pick(language, f"{number} is fully paid ({total}), so no reminder is needed.", f"{number} ka poora payment aa gaya hai ({total}), reminder ki zaroorat nahi.", f"{number} का पूरा भुगतान हो गया है ({total}), रिमाइंडर की ज़रूरत नहीं।")
    elif status == "overpaid":
        reply = _pick(language, f"{number} has been paid more than its total ({received} against {total}). It needs reconciliation, not a reminder.", f"{number} ke liye total se zyada payment aaya hai ({total} ke against {received}). Reminder nahi, reconcile karna hoga.", f"{number} के लिए कुल से ज़्यादा भुगतान आया है ({total} के मुकाबले {received})। रिमाइंडर नहीं, मिलान करना होगा।")
    elif status == "recently_sent":
        reply = _pick(language, f"A reminder for {due} on {number} was already sent to {payer} in the last 24 hours. I won't send a duplicate.", f"{payer} ko {number} ke {due} ka reminder pichhle 24 ghante mein bheja ja chuka hai. Duplicate nahi bhejunga.", f"{payer} को {number} के {due} का रिमाइंडर पिछले 24 घंटों में भेजा जा चुका है। दोबारा नहीं भेजूँगा।")
    elif status == "not_posted":
        reply = _pick(language, f"{number} hasn't been approved yet. Approve it first, then I can prepare a reminder.", f"{number} abhi approve nahi hua. Pehle approve karo, phir reminder bana sakta hoon.", f"{number} अभी स्वीकृत नहीं है। पहले स्वीकृत करें, फिर रिमाइंडर बना सकता हूँ।")
    elif status == "ambiguous":
        reply = _pick(language, f"More than one supplier has an invoice numbered {number}. Which one do you mean?", f"{number} number ke invoice ek se zyada suppliers ke hain. Kaunsa?", f"{number} नंबर के इनवॉइस एक से ज़्यादा सप्लायर के हैं। कौन सा?")
    elif status == "no_invoice":
        reply = _pick(language, "Which invoice should I send a reminder for? Send the invoice number, e.g. INV-1042.", "Kis invoice ka reminder bhejun? Invoice number bhejo, jaise INV-1042.", "किस इनवॉइस का रिमाइंडर भेजूँ? इनवॉइस नंबर भेजें, जैसे INV-1042।")
    else:
        reply = _pick(language, f"I couldn't find an approved invoice numbered {number}.", f"{number} number ka koi approved invoice nahi mila.", f"{number} नंबर का कोई स्वीकृत इनवॉइस नहीं मिला।")
    return reply, result
