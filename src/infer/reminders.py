"""Conversational collection reminders.

Flow: resolve the invoice -> work out what is still owed -> draft one
reminder -> a person approves -> deliver -> audit every step.

Delivery goes to WhatsApp when sending is enabled and the payer is a
connected WhatsApp contact. Otherwise it is delivered to the LedgerFlow
WhatsApp Simulator, and the audit trail records channel "simulator", so a
demo never claims an external message that was not sent.
"""

import logging
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from infer.database import (
    PendingReminderExists,
    create_collection_reminder,
    get_approval_run,
    get_invoice_collection_rows,
    get_party_languages,
    get_reminder_draft,
    get_reminders_for_invoice,
    get_whatsapp_contacts,
    list_approval_runs,
    mark_reminder_decided,
    record_reminder_delivery,
)
from infer.rules.collection_reminders import build_collection_message, decide_collection
from infer.tally.mapping import supplier_key

logger = logging.getLogger(__name__)

INVOICE_REFERENCE = re.compile(r"\b[A-Z][A-Z0-9]*-\d+\b")
RECENTLY_SENT = timedelta(hours=24)


def invoice_number_from_text(text: str) -> str | None:
    match = INVOICE_REFERENCE.search((text or "").upper())
    return match.group(0) if match else None


def resolve_invoice_number(text: str, payload: dict) -> str | None:
    """An invoice number in the message wins; otherwise use the invoice in chat focus."""
    from_text = invoice_number_from_text(text)
    if from_text:
        return from_text
    if payload.get("invoice_number"):
        return str(payload["invoice_number"]).upper()
    run_id = payload.get("run_id")
    if run_id:
        run = get_approval_run(str(run_id))
        number = (run or {}).get("candidate", {}).get("invoice_number")
        if number:
            return str(number).upper()
    return None


def _language_for(payer_name: str) -> str:
    key = supplier_key(payer_name)
    for name, language in get_party_languages().items():
        if supplier_key(name) == key:
            return language or "english"
    return "english"


def _whatsapp_number_for(payer_name: str) -> str | None:
    key = supplier_key(payer_name)
    for contact in get_whatsapp_contacts():
        if contact.get("party_name") and supplier_key(contact["party_name"]) == key and contact.get("status") == "active":
            return contact["phone_number"]
    return None


def _email_for(payer_name: str) -> str | None:
    key = supplier_key(payer_name)
    for contact in get_whatsapp_contacts():
        if contact.get("party_name") and supplier_key(contact["party_name"]) == key and contact.get("status") == "active":
            return contact.get("email")
    return None


def _recently_sent(reminders: list[dict], amount_due: Decimal, now: datetime) -> dict | None:
    for reminder in reminders:
        if reminder["status"] != "sent" or not reminder.get("sent_at"):
            continue
        sent_at = datetime.fromisoformat(reminder["sent_at"])
        if now - sent_at < RECENTLY_SENT and Decimal(reminder.get("amount_due") or 0) == amount_due:
            return reminder
    return None


def prepare_collection_reminder(invoice_number: str | None, translator=None, now: datetime | None = None) -> dict:
    """Draft a reminder for an invoice, or explain why not. Never sends anything."""
    now = now or datetime.now(UTC)
    if not invoice_number:
        return {"status": "no_invoice"}

    rows = get_invoice_collection_rows(invoice_number)
    if not rows:
        unposted = [run for run in list_approval_runs(limit=500) if (run["candidate"].get("invoice_number") or "").upper() == invoice_number.upper()]
        return {"status": "not_posted" if unposted else "not_found", "invoice_number": invoice_number}
    if len({supplier_key(row["supplier_name"] or "") for row in rows}) > 1:
        return {"status": "ambiguous", "invoice_number": invoice_number, "suppliers": sorted({row["supplier_name"] for row in rows})}

    invoice = rows[0]
    payer = invoice["supplier_name"] or "the customer"
    decision = decide_collection(Decimal(invoice["total_amount"]), Decimal(invoice["amount_received"]))
    base = {
        "invoice_number": invoice["invoice_number"],
        "invoice_run_id": invoice["run_id"],
        "payer_name": payer,
        "invoice_total": f"{decision.invoice_total:.2f}",
        "amount_received": f"{decision.amount_received:.2f}",
        "amount_due": f"{decision.amount_due:.2f}",
    }
    if decision.outcome != "remind":
        return {"status": decision.outcome, **base}

    reminders = get_reminders_for_invoice(invoice["invoice_number"])
    pending = next((reminder for reminder in reminders if reminder["status"] == "needs_approval"), None)
    if pending is not None:
        if Decimal(pending.get("amount_due") or 0) == decision.amount_due:
            return {"status": "existing_draft", **base, "reminder": pending}
        # A payment arrived since the draft; its amount is stale.
        mark_reminder_decided(pending["reminder_id"], "superseded")
    sent = _recently_sent(reminders, decision.amount_due, now)
    if sent is not None:
        return {"status": "recently_sent", **base, "reminder": sent}

    language = _language_for(payer)
    message = build_collection_message(payer, invoice["invoice_number"], decision, language, translator)
    try:
        reminder_id = create_collection_reminder(
            run_id=invoice["run_id"],
            invoice_number=invoice["invoice_number"],
            payer_name=payer,
            message=message,
            invoice_total=decision.invoice_total,
            amount_received=decision.amount_received,
            amount_due=decision.amount_due,
            language=language,
            recipient=_whatsapp_number_for(payer),
        )
    except PendingReminderExists:
        existing = next((reminder for reminder in get_reminders_for_invoice(invoice["invoice_number"]) if reminder["status"] == "needs_approval"), None)
        return {"status": "existing_draft", **base, "reminder": existing}
    return {"status": "draft_created", **base, "reminder": get_reminder_draft(reminder_id)}


def provider_message_id(response: dict) -> str | None:
    if response.get("sid"):
        return str(response["sid"])
    messages = response.get("messages") or []
    return str(messages[0].get("id")) if messages and messages[0].get("id") else None


def deliver_reminder(
    reminder: dict,
    send_enabled: bool,
    sender,
    email_send_enabled: bool = False,
    email_sender=None,
) -> dict:
    """Send an approved reminder to every configured channel."""
    phone = reminder.get("recipient")
    email = _email_for(reminder.get("payer_name") or "") if email_send_enabled else None
    attempts = []
    successes = []
    failures = []

    if send_enabled and phone:
        try:
            response = sender(phone, reminder["message"])
        except (RuntimeError, OSError, ValueError) as error:
            attempts.append("whatsapp")
            failures.append({"channel": "whatsapp", "recipient": phone, "error": str(error)})
        else:
            attempts.append("whatsapp")
            successes.append({"channel": "whatsapp", "recipient": phone, "provider_message_id": provider_message_id(response)})

    if email_send_enabled and email and email_sender is not None:
        try:
            response = email_sender(email, reminder["message"])
        except (RuntimeError, OSError, ValueError) as error:
            attempts.append("email")
            failures.append({"channel": "email", "recipient": email, "error": str(error)})
        else:
            attempts.append("email")
            successes.append({"channel": "email", "recipient": email, "provider_message_id": provider_message_id(response)})

    if attempts:
        status = "sent" if not failures else "partial" if successes else "delivery_failed"
        record_reminder_delivery(
            reminder["reminder_id"],
            ",".join(attempts),
            bool(successes),
            phone or email,
            ",".join(item["provider_message_id"] for item in successes if item.get("provider_message_id")) or None,
            error="; ".join(item["error"] for item in failures) or None,
            delivery_state=status,
        )
        if len(attempts) == 1 and attempts[0] == "whatsapp" and not failures:
            return {"status": status, "channel": "whatsapp", "recipient": phone}
        if len(attempts) == 1 and attempts[0] == "whatsapp" and failures:
            return {"status": status, "channel": "whatsapp", "recipient": phone, "error": failures[0]["error"]}
        return {"status": status, "channels": successes, "failures": failures}

    record_reminder_delivery(reminder["reminder_id"], "simulator", True, phone or reminder.get("payer_name"))
    return {"status": "sent", "channel": "simulator", "recipient": phone or reminder.get("payer_name")}
