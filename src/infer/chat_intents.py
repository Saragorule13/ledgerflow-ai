"""Deterministic answers for the dashboard chat simulator.

Numbers in these replies come straight from database rows. No model is asked
to calculate or rephrase amounts, so the reply cannot drift from the ledger.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

ChatIntent = Literal[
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
    if "unmatched" in normalized or "match nahi" in normalized or "not matched" in normalized:
        return "unmatched_payments"
    if any(
        word in normalized
        for word in ("payment", "paid", "baki", "baaki", "balance", "bhugtan", "भुगतान")
    ):
        return "payment_status"
    if any(
        word in normalized
        for word in ("explain", "why", "kyun", "kyon", "samjhao", "held", "hold")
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


def _pick(language: str, english: str, hinglish: str, hindi: str) -> str:
    if language == "hindi":
        return hindi
    if language == "hinglish":
        return hinglish
    return english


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

    if not failures:
        reply = _pick(
            language,
            f"{invoice_number} from {supplier} is {run['status'].replace('_', ' ')}.",
            f"{supplier} ka {invoice_number} abhi {run['status'].replace('_', ' ')} hai.",
            f"{supplier} का {invoice_number} अभी {run['status'].replace('_', ' ')} है।",
        )
        return reply, data

    reasons = "\n".join(f"• {item['rule']}: {item['reason']}" for item in failures[:4])
    header = _pick(
        language,
        f"{invoice_number} from {supplier} is on hold because:",
        f"{supplier} ka {invoice_number} hold par hai kyunki:",
        f"{supplier} का {invoice_number} इन कारणों से रोका गया है:",
    )
    return f"{header}\n{reasons}", data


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
