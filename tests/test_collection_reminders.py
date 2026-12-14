from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from infer import api, reminders
from infer.chat_intents import answer_collection_reminder, detect_chat_intent
from infer.database import PendingReminderExists
from infer.rules.collection_reminders import (
    build_collection_message,
    decide_collection,
    format_rupees,
)

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)


# --- outstanding amount ----------------------------------------------------------


def test_no_payment_reminds_for_full_total():
    decision = decide_collection(Decimal(11800), Decimal(0))
    assert (decision.outcome, decision.amount_due) == ("remind", Decimal("11800.00"))


def test_partial_payment_reminds_for_remainder():
    decision = decide_collection(Decimal(11800), Decimal(5000))
    assert (decision.outcome, decision.amount_due) == ("remind", Decimal("6800.00"))


def test_paid_and_overpaid_get_no_reminder():
    assert decide_collection(Decimal(11800), Decimal(11800)).outcome == "paid"
    assert decide_collection(Decimal(11800), Decimal(12000)).outcome == "overpaid"


def test_rupee_formatting():
    assert format_rupees(Decimal("11800.00")) == "₹11,800"
    assert format_rupees(Decimal("1234567.5")) == "₹12,34,567.50"


def test_messages_state_the_amount_due():
    full = build_collection_message("Sharma Traders & Co.", "INV-1205001", decide_collection(Decimal(11800), Decimal(0)))
    assert "INR 11800.00" in full and "received" not in full
    partial = build_collection_message("Sharma", "INV-1", decide_collection(Decimal(11800), Decimal(5000)), "hinglish")
    assert "INR 5000.00" in partial and "INR 6800.00" in partial


# --- chat wording ----------------------------------------------------------------


def test_reminder_requests_are_detected_before_payment_status():
    assert detect_chat_intent("send a payment reminder for inv-1205001") == "payment_reminder"
    assert detect_chat_intent("sharma ko yaad dila do") == "payment_reminder"
    assert detect_chat_intent("check payment status") == "payment_status"


def test_reply_matches_required_wording():
    reply, _ = answer_collection_reminder(
        {
            "status": "draft_created",
            "invoice_number": "INV-1205001",
            "payer_name": "Sharma Traders & Co.",
            "invoice_total": "11800.00",
            "amount_received": "0.00",
            "amount_due": "11800.00",
        },
        "english",
    )
    assert reply == "I can prepare a reminder for Sharma Traders & Co. for ₹11,800 against invoice INV-1205001. Shall I send it?"


# --- service: resolve, decide, draft, prevent duplicates --------------------------------


@pytest.fixture
def ledger(monkeypatch):
    state = {"received": Decimal(0), "reminders": [], "created": []}

    monkeypatch.setattr(
        reminders,
        "get_invoice_collection_rows",
        lambda number: [
            {
                "invoice_id": 1,
                "run_id": "run-1",
                "invoice_number": "INV-1205001",
                "total_amount": Decimal("11800.00"),
                "supplier_name": "Sharma Traders & Co.",
                "amount_received": state["received"],
            }
        ]
        if number.upper() == "INV-1205001"
        else [],
    )
    monkeypatch.setattr(reminders, "list_approval_runs", lambda limit=500: [])
    monkeypatch.setattr(reminders, "get_reminders_for_invoice", lambda number: state["reminders"])
    monkeypatch.setattr(reminders, "get_party_languages", lambda: {"Sharma Traders & Co.": "english"})
    monkeypatch.setattr(reminders, "get_whatsapp_contacts", list)

    def create(**fields):
        state["created"].append(fields)
        return len(state["created"])

    monkeypatch.setattr(reminders, "create_collection_reminder", create)
    monkeypatch.setattr(reminders, "get_reminder_draft", lambda reminder_id: {"reminder_id": reminder_id, "status": "needs_approval"})
    monkeypatch.setattr(reminders, "mark_reminder_decided", lambda reminder_id, status: state.setdefault("decided", []).append((reminder_id, status)))
    return state


def test_drafts_full_amount_when_nothing_received(ledger):
    result = reminders.prepare_collection_reminder("INV-1205001", now=NOW)
    assert result["status"] == "draft_created"
    assert result["amount_due"] == "11800.00"
    assert ledger["created"][0]["amount_due"] == Decimal("11800.00")
    assert "INR 11800.00" in ledger["created"][0]["message"]


def test_paid_invoice_creates_nothing(ledger):
    ledger["received"] = Decimal("11800.00")
    assert reminders.prepare_collection_reminder("INV-1205001", now=NOW)["status"] == "paid"
    assert ledger["created"] == []


def test_existing_pending_reminder_is_reused(ledger):
    ledger["reminders"] = [{"reminder_id": 9, "status": "needs_approval", "amount_due": "11800.00"}]
    result = reminders.prepare_collection_reminder("INV-1205001", now=NOW)
    assert result["status"] == "existing_draft" and result["reminder"]["reminder_id"] == 9
    assert ledger["created"] == []


def test_stale_pending_reminder_is_superseded(ledger):
    ledger["received"] = Decimal("5000.00")
    ledger["reminders"] = [{"reminder_id": 9, "status": "needs_approval", "amount_due": "11800.00"}]
    result = reminders.prepare_collection_reminder("INV-1205001", now=NOW)
    assert ledger["decided"] == [(9, "superseded")]
    assert result["status"] == "draft_created" and result["amount_due"] == "6800.00"


def test_reminder_sent_in_last_day_is_not_repeated(ledger):
    ledger["reminders"] = [{"reminder_id": 4, "status": "sent", "amount_due": "11800.00", "sent_at": (NOW - timedelta(hours=3)).isoformat()}]
    assert reminders.prepare_collection_reminder("INV-1205001", now=NOW)["status"] == "recently_sent"
    ledger["reminders"][0]["sent_at"] = (NOW - timedelta(hours=30)).isoformat()
    assert reminders.prepare_collection_reminder("INV-1205001", now=NOW)["status"] == "draft_created"


def test_concurrent_duplicate_returns_existing(ledger, monkeypatch):
    def collide(**fields):
        ledger["reminders"] = [{"reminder_id": 11, "status": "needs_approval", "amount_due": "11800.00"}]
        raise PendingReminderExists("INV-1205001")

    monkeypatch.setattr(reminders, "create_collection_reminder", collide)
    result = reminders.prepare_collection_reminder("INV-1205001", now=NOW)
    assert result["status"] == "existing_draft" and result["reminder"]["reminder_id"] == 11


def test_unknown_and_missing_invoice(ledger):
    assert reminders.prepare_collection_reminder("INV-999", now=NOW)["status"] == "not_found"
    assert reminders.prepare_collection_reminder(None, now=NOW)["status"] == "no_invoice"


def test_invoice_resolved_from_text_then_chat_focus(monkeypatch):
    monkeypatch.setattr(reminders, "get_approval_run", lambda run_id: {"candidate": {"invoice_number": "INV-7"}})
    assert reminders.resolve_invoice_number("remind for inv-1205001", {"invoice_number": "INV-1"}) == "INV-1205001"
    assert reminders.resolve_invoice_number("send a reminder", {"invoice_number": "inv-1"}) == "INV-1"
    assert reminders.resolve_invoice_number("send a reminder", {"run_id": "run-7"}) == "INV-7"


# --- delivery happens only after approval -----------------------------------------------


@pytest.fixture
def deliveries(monkeypatch):
    recorded = []
    monkeypatch.setattr(reminders, "record_reminder_delivery", lambda *args, **kwargs: recorded.append((args, kwargs)))
    return recorded


REMINDER = {"reminder_id": 3, "message": "Hello", "recipient": None, "payer_name": "Sharma Traders & Co."}


def test_delivers_to_simulator_when_whatsapp_is_off(deliveries):
    result = reminders.deliver_reminder(REMINDER, send_enabled=False, sender=lambda *a: pytest.fail("must not send"))
    assert result == {"status": "sent", "channel": "simulator", "recipient": "Sharma Traders & Co."}
    assert deliveries[0][0][:3] == (3, "simulator", True)


def test_delivers_on_whatsapp_when_enabled_and_connected(deliveries):
    sent = []
    result = reminders.deliver_reminder(REMINDER | {"recipient": "919999999999"}, True, lambda phone, text: sent.append((phone, text)) or {"sid": "SM1"})
    assert result["channel"] == "whatsapp" and sent == [("919999999999", "Hello")]
    assert deliveries[0][0][4] == "SM1"


def test_records_failed_delivery(deliveries):
    def boom(phone, text):
        raise RuntimeError("Twilio rejected the message")

    result = reminders.deliver_reminder(REMINDER | {"recipient": "919999999999"}, True, boom)
    assert result["status"] == "delivery_failed"
    assert deliveries[0][0][:3] == (3, "whatsapp", False)


def test_delivers_to_whatsapp_and_email(monkeypatch, deliveries):
    monkeypatch.setattr(
        reminders,
        "get_whatsapp_contacts",
        lambda: [{"party_name": "Sharma Traders & Co.", "email": "accounts@sharma.example", "status": "active"}],
    )
    sent = []
    result = reminders.deliver_reminder(
        REMINDER | {"recipient": "919999999999"},
        True,
        lambda phone, text: sent.append(("whatsapp", phone, text)) or {"sid": "WA1"},
        True,
        lambda email, text: sent.append(("email", email, text)) or {"id": "MAIL1"},
    )

    assert result["status"] == "sent"
    assert {item["channel"] for item in result["channels"]} == {"whatsapp", "email"}
    assert {item[0] for item in sent} == {"whatsapp", "email"}
    assert deliveries[0][0][1] == "whatsapp,email"


def test_approve_route_sends_once_without_graph(monkeypatch):
    calls = {"decided": [], "delivered": 0}
    draft = {"reminder_id": 3, "id": 3, "status": "needs_approval", "reminder_type": "collection", "message": "Hello", "recipient": None, "payer_name": "Sharma Traders & Co.", "amount_due": "11800.00"}
    monkeypatch.setattr(api, "get_reminder_draft", lambda reminder_id: draft)

    class NoGraph:
        def invoke(self, *args, **kwargs):
            pytest.fail("collection reminders have no graph thread")

    monkeypatch.setattr(api.app.state, "invoice_graph", NoGraph(), raising=False)

    def decide(reminder_id, status):
        if calls["decided"]:
            raise ValueError("Reminder is missing or is no longer pending")
        calls["decided"].append(status)

    def deliver(reminder, enabled, sender, *args, **kwargs):
        calls["delivered"] += 1
        return {"status": "sent", "channel": "simulator", "recipient": reminder["payer_name"]}

    monkeypatch.setattr(api, "mark_reminder_decided", decide)
    monkeypatch.setattr(api, "deliver_reminder", deliver)

    result = api.approve_reminder(3)
    assert result["status"] == "sent" and result["delivery"]["channel"] == "simulator"
    with pytest.raises(HTTPException) as again:
        api.approve_reminder(3)
    assert again.value.status_code == 409
    assert calls["delivered"] == 1
