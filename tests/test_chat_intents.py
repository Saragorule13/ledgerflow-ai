from datetime import UTC, datetime

from infer import chat_intents
from infer.chat_intents import (
    answer_explain_invoice,
    answer_payment_status,
    answer_today_activity,
    answer_unmatched_payments,
    answer_vendor_report,
    conversational_greeting,
    detect_chat_intent,
    format_inr,
)
from infer.rules.reply_rules import detect_reply_language


def _payment(**overrides):
    payment = {
        "payment_id": 1,
        "utr": "UPI-1",
        "payer_name": "Sharma Traders & Co.",
        "amount": "500.00",
        "match_status": "partial",
        "matched_invoice_number": "DEMO-001",
        "invoice_total": "1180.00",
        "created_at": "2026-12-04T10:00:00+00:00",
    }
    payment.update(overrides)
    return payment


def test_formats_indian_currency_grouping():
    assert format_inr("11800") == "₹11,800.00"
    assert format_inr("1234567.5") == "₹12,34,567.50"
    assert format_inr("680") == "₹680.00"
    assert format_inr(None) == "₹—"


def test_detects_data_backed_intents():
    assert detect_chat_intent("show unmatched payments") == "unmatched_payments"
    assert detect_chat_intent("iska payment pending hai kya?") == "payment_status"
    assert detect_chat_intent("explain the last held invoice") == "explain_invoice"
    assert detect_chat_intent("what is the issue with this invoice?") == "explain_invoice"
    assert detect_chat_intent("show today's invoice activity") == "today_activity"
    assert detect_chat_intent("show pending invoices") is None
    assert detect_chat_intent("unko report karo") == "vendor_report"
    assert detect_chat_intent("tell the vendor about this issue") == "vendor_report"


def test_english_words_are_not_detected_as_hinglish():
    assert detect_reply_language("Check payment status") == "english"
    assert detect_reply_language("Is the payment pending?") == "english"
    assert detect_reply_language("Iska payment pending hai kya?") == "hinglish"
    assert detect_reply_language("Usko reminder bhejo") == "hinglish"


def test_partial_payment_status_reports_remaining_balance_in_hinglish():
    reply, data = answer_payment_status(
        "DEMO-001",
        "1180.00",
        [_payment()],
        [{"reminder_id": 4, "invoice_number": "DEMO-001"}],
        "hinglish",
    )

    assert "₹500.00" in reply
    assert "₹680.00 remaining" in reply
    assert data["amount_due"] == "680.00"
    assert data["reminder"]["reminder_id"] == 4


def test_overpayment_is_not_described_as_settled():
    reply, data = answer_payment_status(
        "DEMO-001",
        "1180.00",
        [_payment(amount="1500.00", match_status="matched")],
        [],
        "english",
    )

    assert data["excess"] == "320.00"
    assert "reconciliation" in reply
    assert "fully paid" not in reply


def test_unmatched_payments_lists_only_open_items():
    reply, data = answer_unmatched_payments(
        [_payment(), _payment(utr="UPI-2", match_status="unmatched", payer_name="Unknown")],
        "english",
    )

    assert [item["utr"] for item in data["payments"]] == ["UPI-2"]
    assert "Unknown" in reply


def test_explains_failed_rules_for_held_invoice():
    reply, data = answer_explain_invoice(
        {
            "run_id": "run-1",
            "status": "held",
            "candidate": {"invoice_number": "INV-9", "supplier_name": "Acme"},
            "rule_results": [
                {"rule_name": "invoice_totals", "status": "pass", "reason": "ok"},
                {"rule_name": "duplicate_invoice", "status": "hold", "reason": "Already exists."},
            ],
        },
        "english",
    )

    assert "Duplicate check: Already exists." in reply
    assert data["failed_rules"] == [{"rule": "Duplicate check", "reason": "Already exists."}]


def test_explains_rejection_from_audit_event():
    reply, data = answer_explain_invoice(
        {
            "run_id": "run-rejected",
            "status": "rejected",
            "candidate": {
                "invoice_number": "WOE-901",
                "supplier_name": "WillowBrook Office Essentials Pvt. Ltd.",
            },
            "rule_results": [],
            "audit_events": [
                {"event_type": "invoice_rejected", "payload": {"reason": "operator_rejected"}}
            ],
        },
        "english",
    )

    assert data["status"] == "rejected"
    assert "rejected" in reply.lower()
    assert "operator" in reply.lower()


def test_posted_invoice_says_no_validation_problem():
    reply, _ = answer_explain_invoice(
        {
            "run_id": "run-posted",
            "status": "posted",
            "candidate": {"invoice_number": "WOE-902", "supplier_name": "WillowBrook"},
            "rule_results": [
                {"rule_name": "invoice_totals", "status": "pass", "reason": "ok"}
            ],
        },
        "english",
    )

    assert "posted" in reply.lower()
    assert "no validation problem" in reply.lower()


def test_vendor_report_quotes_failed_rule_and_returns_outbound_message():
    reply, data = answer_vendor_report(
        {
            "run_id": "run-vertex",
            "status": "held",
            "candidate": {
                "invoice_number": "VCS-001",
                "supplier_name": "Vertex Cable Systems",
            },
            "rule_results": [
                {
                    "rule_name": "invoice_totals",
                    "status": "hold",
                    "reason": "Stated total ₹10,620.00 does not match calculated total ₹14,160.00.",
                }
            ],
        },
        "hinglish",
    )

    assert "Vertex Cable Systems" in reply
    assert "hold par" in reply
    assert data["outbound_message"]["supplier"] == "Vertex Cable Systems"
    assert "₹10,620.00" in data["outbound_message"]["text"]
    assert "₹14,160.00" in data["outbound_message"]["text"]


def test_today_activity_counts_last_24_hours():
    now = datetime(2026, 12, 4, 12, tzinfo=UTC)
    reply, data = answer_today_activity(
        [
            {"status": "held", "created_at": "2026-12-04T09:00:00+00:00"},
            {"status": "archived", "created_at": "2026-12-04T10:00:00+00:00"},
            {"status": "posted", "created_at": "2026-12-01T09:00:00+00:00"},
        ],
        [_payment()],
        "english",
        now=now,
    )

    assert data == {"invoices": 1, "by_status": {"held": 1}, "payments": 1}
    assert "1 invoice(s)" in reply


def test_non_english_language_is_translated(monkeypatch):
    chat_intents._TRANSLATION_CACHE.clear()
    monkeypatch.setattr(
        chat_intents, "translate_text", lambda text, language: f"[{language}] {text}"
    )

    assert conversational_greeting("marathi").startswith("[marathi] ")


def test_translation_is_cached_once_per_template(monkeypatch):
    chat_intents._TRANSLATION_CACHE.clear()
    calls = []
    monkeypatch.setattr(
        chat_intents,
        "translate_text",
        lambda text, language: calls.append(1) or f"[{language}] {text}",
    )

    conversational_greeting("gujarati")
    conversational_greeting("gujarati")

    assert len(calls) == 1


def test_translation_failure_falls_back_to_english(monkeypatch):
    chat_intents._TRANSLATION_CACHE.clear()
    monkeypatch.setattr(chat_intents, "translate_text", lambda text, language: None)

    assert conversational_greeting("marathi").startswith("Hi! I")


def test_builtin_languages_skip_translation(monkeypatch):
    calls = []
    monkeypatch.setattr(chat_intents, "translate_text", lambda *args: calls.append(args))

    assert conversational_greeting("english").startswith("Hi!")
    assert "नमस्ते" in conversational_greeting("hindi")
    assert "Main LedgerFlow" in conversational_greeting("hinglish")
    assert calls == []
