import hashlib
import json
import logging
import re
import secrets
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

import psycopg
from fastapi import (
    BackgroundTasks,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from langgraph.types import Command
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from infer.adapters.email import send_email
from infer.adapters.evolution_whatsapp import (
    download_evolution_media,
    evolution_media_key,
    parse_evolution_event,
    send_evolution_text,
    verify_evolution_secret,
)
from infer.adapters.fake_extractor import extract_invoice
from infer.adapters.file_upload import (
    UploadValidationError,
    store_upload,
)
from infer.adapters.payment_csv import PaymentCsvValidationError, parse_payment_csv
from infer.adapters.pdf_renderer import render_pdf_pages
from infer.adapters.sie_classify import classify_blocked_itc
from infer.adapters.sie_client import SIEUnavailableError, enrichments_enabled, model
from infer.adapters.sie_entities import invoice_references
from infer.adapters.sie_extractor import extract_invoice_with_sie
from infer.adapters.sie_guard import check_inbound_safety
from infer.adapters.sie_hsn_reranker import (
    rerank_hsn_candidates,
)
from infer.adapters.sie_ocr import document_text as ocr_document_text
from infer.adapters.sie_pii import redact_text
from infer.adapters.sie_responder import generate_invoice_reply
from infer.adapters.sie_search import embed_texts, similarity_scores
from infer.adapters.sie_transcriber import TranscriptionError, transcribe_voice_note
from infer.adapters.sie_translate import translate as translate_text
from infer.adapters.twilio_whatsapp import (
    download_twilio_media,
    parse_twilio_message,
    send_twilio_message,
    verify_twilio_signature,
)
from infer.adapters.voice_notes import VoiceNoteError, normalize_voice_note
from infer.adapters.waha_whatsapp import (
    download_waha_media,
    parse_waha_event,
    send_waha_text,
    verify_waha_secret,
)
from infer.adapters.whatsapp import parse_meta_message, verify_meta_signature
from infer.adapters.whatsapp_media import WhatsAppMediaError, download_meta_media
from infer.adapters.whatsapp_outbound import (
    WhatsAppOutboundError,
    build_text_approval_prompt,
    build_text_message,
    parse_approval_reply,
    parse_text_approval,
    send_meta_message,
)
from infer.adapters.whatsapp_routing import route_inbound_message
from infer.chat_intents import (
    answer_collection_reminder,
    answer_explain_invoice,
    answer_payment_status,
    answer_period_report,
    answer_supplier_context,
    answer_today_activity,
    answer_unmatched_payments,
    answer_vendor_report,
    conversational_greeting,
    conversational_help,
    conversational_invoice_prompt,
    conversational_pending,
    conversational_unknown,
    detect_chat_intent,
    localize,
)
from infer.chat_text import say
from infer.config import get_settings
from infer.database import (
    APPROVAL_RUN_STATUSES,
    archive_demo_approval_runs,
    candidate_hash,
    check_database,
    delete_whatsapp_onboarding,
    get_approval_run,
    get_approval_run_detail,
    get_chat_session,
    get_existing_invoice_keys,
    get_open_invoices,
    get_party_languages,
    get_party_names,
    get_pending_approval_runs,
    get_pending_reminder_drafts,
    get_reminder_draft,
    get_reminders_for_invoice,
    get_tally_batch_export,
    get_tally_export,
    get_tally_settings,
    get_whatsapp_contact,
    get_whatsapp_contacts,
    get_whatsapp_messages,
    get_whatsapp_onboarding,
    insert_audit_event,
    list_approval_runs,
    list_audit_events,
    list_payments,
    list_posted_invoices,
    list_tally_batch_exports,
    list_tally_exports,
    list_tally_stock_items,
    list_tally_supplier_ledgers,
    mark_approval_run_rejected,
    mark_reminder_decided,
    override_held_approval_run,
    register_party_from_chat,
    save_approval_run,
    save_chat_session,
    save_payment_match,
    save_reminder_draft,
    save_tally_settings,
    save_tally_stock_item,
    save_tally_supplier_ledger,
    save_whatsapp_contact,
    save_whatsapp_message,
    save_whatsapp_onboarding,
    search_hsn_codes,
    search_party_embeddings,
    update_whatsapp_contact_language,
    update_whatsapp_message,
    upsert_party_embedding,
    verify_audit_chain,
    verify_candidate_hmac,
)
from infer.dialogue import (
    clear_pending,
    parse_confirmation,
    pending_from_session,
    with_pending,
)
from infer.graph.runtime import graph_lifespan
from infer.language import (
    LANGUAGE_LABELS,
    is_language_menu_request,
    language_menu,
    parse_language_command,
    parse_language_option,
)
from infer.privacy.crypto import validate_privacy_config, verify_hmac
from infer.privacy.dlp import screen_outbound
from infer.privacy.logging import install_log_redaction
from infer.privacy.media import read_media, write_media
from infer.reminders import (
    deliver_reminder,
    invoice_number_from_text,
    prepare_collection_reminder,
    resolve_invoice_number,
)
from infer.reports import generate_vendor_report, normalize_period, parse_report_period
from infer.rules.confidence_rules import (
    validate_extraction_confidence,
)
from infer.rules.duplicate_rules import ExistingInvoice, validate_duplicate_invoice
from infer.rules.evidence_rules import validate_document_evidence
from infer.rules.gst_rules import (
    GSTIN_PATTERN,
    validate_blocked_categories,
    validate_gstin_format,
    validate_mock_gstr_2b,
)
from infer.rules.hsn_matching import HSNCandidate, validate_hsn_predictions
from infer.rules.hsn_rules import validate_invoice_hsn
from infer.rules.invoice_rules import validate_invoice_totals
from infer.rules.party_matching import PartyCandidate, match_party
from infer.rules.payment_matching import (
    OpenInvoice,
    match_payments,
    referenced_invoice_numbers,
)
from infer.rules.payment_reminders import build_payment_reminder
from infer.rules.reply_rules import detect_reply_language, resolve_reply_language
from infer.schemas.inbound import InboundMessage
from infer.schemas.invoice import NormalizedInput
from infer.tally.mapping import DEFAULTS as TALLY_DEFAULTS
from infer.tally.mapping import supplier_key as tally_supplier_key
from infer.tally.service import FORMATS as TALLY_FORMATS
from infer.tally.service import BatchExportEmpty as TallyBatchExportEmpty
from infer.tally.service import DebitNoteBlocked as TallyDebitNoteBlocked
from infer.tally.service import ExportAlreadyExists as TallyExportAlreadyExists
from infer.tally.service import ExportBlocked as TallyExportBlocked
from infer.tally.service import ExportNotFound as TallyExportNotFound
from infer.tally.service import MastersUnavailable as TallyMastersUnavailable
from infer.tally.service import PaymentExportNotFound as TallyPaymentNotFound
from infer.tally.service import build_masters as build_tally_masters
from infer.tally.service import create_batch_export as create_tally_batch
from infer.tally.service import create_debit_note as create_tally_debit_note
from infer.tally.service import create_export as create_tally
from infer.tally.service import export_payment as export_tally_payment
from infer.tally.service import preview_debit_note as preview_tally_debit_note
from infer.tally.service import preview_export as preview_tally
from infer.tally.service import preview_payment_export as preview_tally_payment
from infer.tally.setup_chat import is_setup_request as is_tally_setup_request
from infer.tally.setup_chat import t as tally_setup_text
from infer.tally.setup_service import handle_tally_setup_text
from infer.tally.stock_items import item_key as stock_item_key

settings = get_settings()
validate_privacy_config()
install_log_redaction()
logging.getLogger("infer").setLevel(logging.INFO)
if not logging.getLogger("infer").handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    logging.getLogger("infer").addHandler(_handler)
logger = logging.getLogger(__name__)
SEEN_WHATSAPP_MESSAGE_IDS: set[str] = set()
WHATSAPP_INBOUND_QUEUE: list[dict] = []


def _apply_outbound_dlp(recipient: str, text: str) -> str:
    if not settings.privacy_dlp_enabled or not text:
        return text
    try:
        contact = get_whatsapp_contact(recipient) or {}
        contacts = get_whatsapp_contacts()
    except Exception:  # noqa: BLE001 - DLP must not break sending
        contact, contacts = {}, []
    allowed = {
        recipient,
        contact.get("phone_number"),
        contact.get("party_name"),
        contact.get("gstin"),
        contact.get("email"),
    }
    forbidden = set()
    for other in contacts:
        if other.get("phone_number") == contact.get("phone_number"):
            continue
        for key in ("phone_number", "party_name", "gstin", "email"):
            if other.get(key):
                forbidden.add(str(other[key]))
    result = screen_outbound(
        text,
        recipient=recipient,
        allowed_values={value for value in allowed if value},
        forbidden_values=forbidden,
        owner=is_whatsapp_admin(recipient),
    )
    if not result.safe:
        try:
            insert_audit_event(
                "privacy-dlp",
                "privacy_dlp_blocked",
                {
                    "recipient_hash": hashlib.sha256(
                        recipient.encode("utf-8")
                    ).hexdigest(),
                    "categories": result.categories,
                    "reasons": result.reasons,
                },
            )
        except Exception:  # noqa: BLE001 - DLP audit must not block sending
            logger.warning("Could not record outbound DLP event")
    return result.redacted


def send_whatsapp_text(
    recipient: str,
    text: str,
    inbound_message_id: str | None = None,
) -> dict:
    text = _apply_outbound_dlp(recipient, text)
    if not settings.whatsapp_send_enabled:
        logger.warning(
            "WhatsApp outbound skipped: enabled=%s provider=%s",
            settings.whatsapp_send_enabled,
            settings.whatsapp_provider,
        )
        response = {"status": "skipped"}
        if inbound_message_id:
            update_whatsapp_message(inbound_message_id, "replied", response_text=text)
        return response

    if settings.whatsapp_provider == "twilio":
        if not (
            settings.twilio_account_sid
            and settings.twilio_auth_token
            and settings.twilio_whatsapp_from
        ):
            raise WhatsAppOutboundError("Twilio WhatsApp configuration is incomplete.")
        response = send_twilio_message(
            settings.twilio_account_sid,
            settings.twilio_auth_token,
            settings.twilio_whatsapp_from,
            recipient,
            text,
            settings.twilio_content_sid,
            settings.twilio_template_variables,
        )
        logger.info(
            "Twilio accepted WhatsApp message: recipient=%s message_sid=%s",
            recipient,
            response.get("sid"),
        )
        if inbound_message_id:
            update_whatsapp_message(inbound_message_id, "replied", response_text=text)
        return response

    if settings.whatsapp_provider == "evolution":
        if not (
            settings.evolution_base_url
            and settings.evolution_api_key
            and settings.evolution_instance
        ):
            raise WhatsAppOutboundError("Evolution WhatsApp configuration is incomplete.")
        response = send_evolution_text(
            settings.evolution_base_url,
            settings.evolution_api_key,
            settings.evolution_instance,
            recipient,
            text,
        )
        logger.info("Evolution accepted WhatsApp message: recipient=%s", recipient)
        if inbound_message_id:
            update_whatsapp_message(inbound_message_id, "replied", response_text=text)
        return response

    if settings.whatsapp_provider == "waha":
        if not (settings.waha_base_url and settings.waha_session):
            raise WhatsAppOutboundError("WAHA WhatsApp configuration is incomplete.")
        response = send_waha_text(
            settings.waha_base_url,
            settings.waha_api_key,
            settings.waha_session,
            recipient,
            text,
        )
        logger.info("WAHA accepted WhatsApp message: recipient=%s", recipient)
        if inbound_message_id:
            update_whatsapp_message(inbound_message_id, "replied", response_text=text)
        return response

    if not (settings.whatsapp_access_token and settings.whatsapp_phone_number_id):
        raise WhatsAppOutboundError("Meta WhatsApp configuration is incomplete.")
    response = send_meta_message(
        settings.whatsapp_phone_number_id,
        settings.whatsapp_access_token,
        build_text_message(recipient, text),
        settings.whatsapp_graph_api_version,
    )
    logger.info(
        "Meta accepted WhatsApp message: recipient=%s message_id=%s",
        recipient,
        (response.get("messages") or [{}])[0].get("id"),
    )
    if inbound_message_id:
        update_whatsapp_message(inbound_message_id, "replied", response_text=text)
    return response


def safe_send_whatsapp_text(
    recipient: str,
    text: str,
    inbound_message_id: str | None = None,
) -> dict:
    """Best-effort background reply; outbound failure must not kill processing."""
    try:
        return send_whatsapp_text(recipient, text, inbound_message_id)
    except (WhatsAppOutboundError, OSError, RuntimeError, ValueError) as error:
        logger.error("WhatsApp reply failed for %s: %s", recipient, error)
        return {"status": "failed", "error": str(error)}


def _phone_digits(sender_id: str) -> str:
    return "".join(character for character in sender_id if character.isdigit())


def is_whatsapp_admin(sender_id: str) -> bool:
    """Owner numbers from WHATSAPP_ADMIN_NUMBERS; compared on digits so +91 and whatsapp: prefixes match."""
    admins = {_phone_digits(number) for number in settings.whatsapp_admin_numbers.split(",")}
    admins.discard("")
    return _phone_digits(sender_id) in admins


def is_vendor_registration_request(normalized: str) -> bool:
    return any(
        phrase in normalized
        for phrase in (
            "add vendor",
            "add this vendor",
            "add this supplier",
            "register vendor",
            "register this vendor",
            "register this supplier",
            "save vendor",
            "save this vendor",
            "save this supplier",
            "add supplier",
            "register supplier",
            "naya vendor",
            "isko add karo",
            "isko vendor list mein add karo",
            "vendor ko add karo",
            "vendor add",
            "supplier add",
        )
    )


def register_vendor_from_run(run_id: str | None, language: str) -> tuple[str, dict]:
    run = get_approval_run_detail(str(run_id)) if run_id else None
    candidate = (run or {}).get("candidate") or {}
    name = str(candidate.get("supplier_name") or "").strip()
    gstin = str(candidate.get("supplier_gstin") or "").strip().upper()
    if not name or not gstin:
        fallback = "I need the supplier name and GSTIN from an invoice before I can add this vendor."
        return generate_invoice_reply({"event": "vendor_registration_missing_fields"}, language, fallback), {"status": "missing_fields"}

    register_party_from_chat(name, gstin, language, str(run_id) if run_id else None)
    safe_refresh_party_embedding(name)
    failed = [item for item in (run or {}).get("rule_results", []) if item.get("status") != "pass"]
    fallback = (
        f"I added {name} to your vendor list with GSTIN {gstin}. "
        "The invoice still needs to be rechecked before posting."
    )
    if failed:
        fallback += " Remaining checks: " + "; ".join(item.get("reason", "Needs review") for item in failed[:3])
    reply = generate_invoice_reply(
        {
            "event": "vendor_registered_from_chat",
            "supplier_name": name,
            "gstin": gstin,
            "remaining_checks": failed[:3],
            "next_action": "re-upload the invoice or review the remaining holds",
        },
        language,
        fallback,
    )
    return reply, {"status": "registered", "supplier_name": name, "gstin": gstin, "run_id": run_id, "remaining_checks": failed[:3]}


def resolve_whatsapp_approval(
    approval_id: str,
    decision: str,
    language: str = "english",
) -> str:
    """Apply a text approval/rejection and return the reply for WhatsApp."""
    if approval_id.startswith("reminder-"):
        try:
            reminder_id = int(approval_id.removeprefix("reminder-"))
        except ValueError:
            return say(language, "reminder_invalid_id")
        try:
            result = (
                approve_reminder(reminder_id)
                if decision == "approve"
                else reject_reminder(reminder_id)
            )
        except HTTPException as error:
            return say(language, "approval_failed", detail=error.detail)
        invoice = result.get("invoice_number") or "the invoice"
        if decision == "approve":
            return say(
                language,
                "approval_reminder_approved",
                invoice=invoice,
                status=result.get("status"),
            )
        return say(language, "approval_reminder_rejected", invoice=invoice)

    if approval_id.startswith("invoice-"):
        run_id = approval_id.removeprefix("invoice-")
        try:
            result = (
                approve_fake_invoice(run_id)
                if decision == "approve"
                else reject_fake_invoice(run_id)
            )
        except HTTPException as error:
            return say(language, "approval_failed", detail=error.detail)
        candidate = result.get("candidate") or {}
        label = candidate.get("invoice_number") or run_id
        if decision == "approve":
            reply = say(language, "approval_invoice_approved", invoice=label)
            auto = result.get("auto_export") or {}
            if auto.get("file_name"):
                reply += f"\nTallyPrime voucher ready: {auto['file_name']}."
            return reply
        return say(language, "approval_invoice_rejected", invoice=label)

    return say(language, "approval_unsupported")


def _remember_reminder_pending(conversation_id: str, result: dict) -> None:
    """Arm the next turn after a reminder lookup.

    ``no_invoice`` asks which invoice; a ready draft stores the reminder id so a
    later "yes" sends it instead of starting intent detection over.
    """
    status = result.get("status")
    if status == "no_invoice":
        save_chat_session(
            conversation_id,
            with_pending("payment_reminder", {}, last_intent="payment_reminder"),
        )
        return
    if status in {"draft_created", "existing_draft"}:
        reminder = result.get("reminder") or {}
        reminder_id = reminder.get("reminder_id") or reminder.get("id")
        if reminder_id:
            save_chat_session(
                conversation_id,
                with_pending(
                    "send_reminder",
                    {"reminder_id": reminder_id},
                    last_intent="payment_reminder",
                ),
            )
            return
    save_chat_session(conversation_id, clear_pending(last_intent="payment_reminder"))


def _answer_pending_dialogue(
    conversation_id: str,
    saved_session: dict | None,
    text: str,
    language: str,
) -> str | None:
    """Resolve a pending confirmation/clarification, else None to continue."""
    pending_intent, pending_slots = pending_from_session(saved_session)
    if not pending_intent:
        return None

    if pending_intent == "language":
        choice = parse_language_option(text)
        if choice is None:
            return (
                say(language, "invalid_language_choice")
                + "\n\n"
                + language_menu()
            )
        if conversation_id.startswith("whatsapp:"):
            update_whatsapp_contact_language(
                conversation_id.removeprefix("whatsapp:"), choice
            )
        update = {"language": choice, **clear_pending(last_intent="language")}
        save_chat_session(conversation_id, update)
        return say(
            choice,
            "language_switched",
            language_label=LANGUAGE_LABELS.get(choice, choice.title()),
        )

    if pending_intent == "send_reminder":
        confirmed = parse_confirmation(text)
        reminder_id = pending_slots.get("reminder_id")
        if confirmed is None or not reminder_id:
            save_chat_session(conversation_id, clear_pending(last_intent="send_reminder"))
            return None
        try:
            if confirmed:
                result = approve_reminder(int(reminder_id))
                reply = say(
                    language,
                    "approval_reminder_approved",
                    invoice=result.get("invoice_number", "the invoice"),
                    status=result.get("status"),
                )
            else:
                result = reject_reminder(int(reminder_id))
                reply = say(
                    language,
                    "approval_reminder_rejected",
                    invoice=result.get("invoice_number", "the invoice"),
                )
        except (HTTPException, TypeError, ValueError) as error:
            detail = getattr(error, "detail", str(error))
            reply = say(language, "approval_failed", detail=detail)
        save_chat_session(conversation_id, clear_pending(last_intent="send_reminder"))
        return reply

    if pending_intent == "supplier_lookup":
        resolved = resolve_supplier_context(text)
        if resolved is not None:
            reply, _ = answer_supplier_context(resolved, language)
            if resolved.get("ambiguous"):
                save_chat_session(
                    conversation_id,
                    with_pending(
                        "supplier_lookup",
                        {"intent": pending_slots.get("intent")},
                        last_intent="supplier_lookup",
                    ),
                )
            else:
                save_chat_session(
                    conversation_id, clear_pending(last_intent="supplier_lookup")
                )
            return reply
        save_chat_session(conversation_id, clear_pending(last_intent="supplier_lookup"))
        return None

    if pending_intent == "payment_reminder":
        number = invoice_number_from_text(text)
        if not number:
            save_chat_session(conversation_id, clear_pending(last_intent="payment_reminder"))
            return None
        result = prepare_collection_reminder(
            number,
            translator=translate_text if enrichments_enabled() else None,
        )
        reply, _ = answer_collection_reminder(result, language)
        _remember_reminder_pending(conversation_id, result)
        return reply

    save_chat_session(conversation_id, clear_pending())
    return None


def handle_whatsapp_text(message: InboundMessage, queued: dict) -> None:
    text = (message.text or "").strip()
    normalized = text.casefold()
    language = resolve_reply_language(text)
    contact = get_whatsapp_contact(message.sender_id)
    session = get_whatsapp_onboarding(message.sender_id)
    conversation_id = f"whatsapp:{_phone_digits(message.sender_id)}"

    if contact and contact["status"] == "active":
        pending = [
            approval
            for approval in get_pending_approval_runs()
            if approval.get("sender_id") in {None, message.sender_id}
        ]

        saved_session = get_chat_session(conversation_id)
        preference = (contact or {}).get("language")
        party_language = None
        if preference is None and contact and contact.get("party_name"):
            party_language = _party_language(
                contact["party_name"], get_party_languages()
            )
        language = resolve_reply_language(
            text,
            (saved_session or {}).get("language"),
            party_language,
            preference=preference,
        )
        pending_reply = _answer_pending_dialogue(
            conversation_id, saved_session, text, language
        )
        if pending_reply is not None:
            queued["processing_status"] = "replied"
            update_whatsapp_message(message.message_id, "replied")
            send_whatsapp_text(message.sender_id, pending_reply, message.message_id)
            return

        if is_language_menu_request(text):
            save_chat_session(conversation_id, with_pending("language", {}))
            reply = language_menu()
            queued["processing_status"] = "replied"
            update_whatsapp_message(message.message_id, "replied")
            send_whatsapp_text(message.sender_id, reply, message.message_id)
            return

        language_command = parse_language_command(text)
        if language_command is not None:
            language = language_command
            update_whatsapp_contact_language(
                (contact or {}).get("phone_number") or _phone_digits(message.sender_id),
                language,
            )
            save_chat_session(conversation_id, {"language": language})
            reply = say(
                language,
                "language_switched",
                language_label=LANGUAGE_LABELS.get(language, language.title()),
            )
            queued["processing_status"] = "replied"
            update_whatsapp_message(message.message_id, "replied")
            send_whatsapp_text(message.sender_id, reply, message.message_id)
            return

        approval = parse_text_approval(text)
        setup = (
            handle_tally_setup_text(f"whatsapp:{_phone_digits(message.sender_id)}", text, f"whatsapp:{message.sender_id}")
            if approval is None and is_whatsapp_admin(message.sender_id)
            else None
        )
        if approval is not None:
            approval_id, decision = approval
            reply = resolve_whatsapp_approval(approval_id, decision, language)
        elif setup is not None:
            reply = setup["reply"]
        elif is_tally_setup_request(text):
            reply = tally_setup_text(language, "owner_only")
        elif normalized.startswith("join "):
            reply = say(
                language,
                "join_connected",
                name=contact.get('party_name') or 'there',
            )
        elif normalized in {"hi", "hello", "hey", "namaste"}:
            reply = say(
                language,
                "greeting",
                name=contact.get('party_name') or 'there',
            )
        elif normalized in {"help", "menu", "options"}:
            reply = say(language, "help")
            if is_whatsapp_admin(message.sender_id):
                reply += say(language, "help_tally")
                reply += say(language, "help_reports")
        elif is_vendor_registration_request(normalized):
            reply, _ = register_vendor_from_run(
                (saved_session or {}).get("active_run_id"),
                language,
            )
        elif (
            (intent := detect_chat_intent(normalized)) == "period_report"
            and not is_whatsapp_admin(message.sender_id)
        ):
            reply = say(language, "report_owner_only")
        elif (intent := detect_chat_intent(normalized)) is not None:
            chat_payload = {"message": text}
            supplier_context = resolve_supplier_context(text)
            if not supplier_context and saved_session and saved_session.get("active_supplier_name"):
                supplier_context = resolve_supplier_context(saved_session["active_supplier_name"])
            if supplier_context and supplier_context.get("ambiguous"):
                reply, _ = answer_supplier_context(supplier_context, language)
                save_chat_session(
                    conversation_id,
                    with_pending("supplier_lookup", {"intent": intent}, last_intent=intent),
                )
            else:
                if supplier_context:
                    chat_payload["supplier_context"] = supplier_context
                    if supplier_context.get("latest_invoice_number"):
                        chat_payload["invoice_number"] = supplier_context["latest_invoice_number"]
                    if supplier_context.get("latest_run_id"):
                        chat_payload["run_id"] = supplier_context["latest_run_id"]
                elif saved_session and saved_session.get("active_run_id"):
                    chat_payload["run_id"] = saved_session["active_run_id"]
                reply, data = answer_chat_intent(intent, chat_payload, language)
                if intent == "payment_reminder":
                    _remember_reminder_pending(conversation_id, data)
                save_chat_session(
                    conversation_id,
                    {
                        "active_supplier_name": (supplier_context or {}).get("supplier_name") or (saved_session or {}).get("active_supplier_name") or contact.get("party_name"),
                        "active_supplier_gstin": (supplier_context or {}).get("supplier_gstin") or (saved_session or {}).get("active_supplier_gstin") or contact.get("gstin"),
                        "active_invoice_number": chat_payload.get("invoice_number") or (saved_session or {}).get("active_invoice_number"),
                        "active_run_id": (saved_session or {}).get("active_run_id"),
                        "language": language,
                    },
                )
        elif normalized in {"pending", "status", "my invoices", "review queue"}:
            if not pending:
                reply = say(language, "queue_clear")
            else:
                lines = [say(language, "queue_header")]
                for approval in pending[:5]:
                    candidate = approval.get("candidate", {})
                    lines.append(
                        f"• {candidate.get('invoice_number', 'Unknown')} — "
                        f"INR {candidate.get('total_amount', 'unknown')} ({approval['status']})"
                    )
                if len(pending) > 5:
                    lines.append(say(language, "queue_more", count=len(pending) - 5))
                reply = "\n".join(lines)
        elif normalized in {"reset", "restart", "change business"}:
            delete_whatsapp_onboarding(message.sender_id)
            reply = say(language, "reset")
        else:
            reply = say(language, "fallback")

        queued["processing_status"] = "replied"
        update_whatsapp_message(message.message_id, "replied")
        send_whatsapp_text(message.sender_id, reply, message.message_id)
        return

    if session is None:
        if normalized.startswith("join "):
            reply = say(language, "sandbox_connected")
            save_whatsapp_onboarding(message.sender_id, "awaiting_start")
        elif normalized not in {"start", "hi", "hello", "hey", "namaste"}:
            reply = say(language, "welcome_start")
            save_whatsapp_onboarding(message.sender_id, "awaiting_start")
        else:
            reply = language_menu()
            save_whatsapp_onboarding(message.sender_id, "awaiting_language")
        queued["processing_status"] = "onboarding"
        update_whatsapp_message(message.message_id, "onboarding")
        send_whatsapp_text(message.sender_id, reply, message.message_id)
        return

    if session["state"] == "awaiting_start":
        save_whatsapp_onboarding(message.sender_id, "awaiting_language")
        queued["processing_status"] = "onboarding"
        update_whatsapp_message(message.message_id, "onboarding")
        send_whatsapp_text(message.sender_id, language_menu(), message.message_id)
        return

    if session["state"] == "awaiting_language":
        choice = parse_language_option(text)
        if choice is None:
            reply = say(language, "invalid_language_choice") + "\n\n" + language_menu()
            queued["processing_status"] = "onboarding"
            update_whatsapp_message(message.message_id, "onboarding", error="Invalid language")
            send_whatsapp_text(message.sender_id, reply, message.message_id)
            return
        save_whatsapp_onboarding(
            message.sender_id, "awaiting_business_name", language=choice
        )
        save_chat_session(
            f"whatsapp:{_phone_digits(message.sender_id)}", {"language": choice}
        )
        queued["processing_status"] = "onboarding"
        update_whatsapp_message(message.message_id, "onboarding")
        send_whatsapp_text(message.sender_id, say(choice, "ask_name"), message.message_id)
        return

    if session["state"] == "awaiting_business_name":
        save_whatsapp_onboarding(message.sender_id, "awaiting_gstin", party_name=text)
        onboarding_language = session.get("language") or "english"
        queued["processing_status"] = "onboarding"
        update_whatsapp_message(message.message_id, "onboarding")
        send_whatsapp_text(
            message.sender_id, say(onboarding_language, "ask_gstin"), message.message_id
        )
        return

    onboarding_language = session.get("language") or "english"
    gstin = re.sub(r"\s+", "", text).upper()
    if not re.fullmatch(r"[0-9A-Z]{15}", gstin):
        queued["processing_status"] = "onboarding"
        update_whatsapp_message(message.message_id, "onboarding", error="Invalid GSTIN")
        send_whatsapp_text(
            message.sender_id,
            say(onboarding_language, "invalid_gstin"),
            message.message_id,
        )
        return

    save_whatsapp_contact(
        message.sender_id,
        session["party_name"],
        gstin,
        language=onboarding_language,
    )
    register_party_from_chat(session["party_name"], gstin, onboarding_language)
    safe_refresh_party_embedding(session["party_name"])
    save_chat_session(
        f"whatsapp:{_phone_digits(message.sender_id)}",
        {"language": onboarding_language},
    )
    delete_whatsapp_onboarding(message.sender_id)
    queued["processing_status"] = "onboarded"
    update_whatsapp_message(message.message_id, "onboarded")
    send_whatsapp_text(
        message.sender_id,
        say(onboarding_language, "onboarded", name=session["party_name"]),
        message.message_id,
    )


def build_invoice_update(result: dict, language: str = "english") -> str:
    candidate = result.get("candidate", {})
    invoice_number = candidate.get("invoice_number", "the invoice")
    total = candidate.get("total_amount", "the detected total")
    supplier = candidate.get("supplier_name", "the supplier")
    if result.get("status") == "held":
        failed_rules = [
            rule
            for rule in result.get("rule_results", [])
            if rule.get("status") != "pass"
        ]
        reason = failed_rules[0].get("reason") if failed_rules else "A validation rule needs attention."
        fallback = localize(
            language,
            (
                f"I found invoice {invoice_number} from {supplier} for INR {total}.\n"
                f"I found a validation issue: {reason}\n"
                "I've added it to the review queue."
            ),
            (
                f"Invoice {invoice_number} ({supplier}) INR {total} mila.\n"
                f"Ek validation issue hai: {reason}\n"
                "Maine ise review queue mein daal diya hai."
            ),
            (
                f"मुझे {supplier} से इनवॉइस {invoice_number} INR {total} मिला।\n"
                f"एक जाँच समस्या मिली: {reason}\n"
                "मैंने इसे समीक्षा सूची में जोड़ दिया है।"
            ),
        )
        return generate_invoice_reply(
            {
                "event": "invoice_validation_hold",
                "invoice_number": invoice_number,
                "supplier": supplier,
                "total_amount": str(total),
                "reason": reason,
            },
            language,
            fallback,
        )
    fallback = localize(
        language,
        (
            f"Invoice received from {supplier}.\n"
            f"I found invoice {invoice_number} for INR {total}.\n"
            "I've added it to the review queue for approval."
        ),
        (
            f"{supplier} ka invoice mila.\n"
            f"Invoice {invoice_number} INR {total} mila.\n"
            "Maine ise approval ke liye review queue mein daal diya hai."
        ),
        (
            f"{supplier} से इनवॉइस मिला।\n"
            f"मुझे इनवॉइस {invoice_number} INR {total} मिला।\n"
            "मैंने इसे मंज़ूरी के लिए समीक्षा सूची में जोड़ दिया है।"
        ),
    )
    return generate_invoice_reply(
        {
            "event": "invoice_received",
            "invoice_number": invoice_number,
            "supplier": supplier,
            "total_amount": str(total),
        },
        language,
        fallback,
    )


async def process_whatsapp_message(message: InboundMessage) -> None:
    """Download and process an inbound Meta media message when enabled."""
    queued = next(
        (item for item in WHATSAPP_INBOUND_QUEUE if item["message_id"] == message.message_id),
        None,
    )
    if queued is None:
        return

    provider = queued.get("provider") or settings.whatsapp_provider

    if message.message_type == "text":
        try:
            handle_whatsapp_text(message, queued)
        except (HTTPException, KeyError, IndexError, TypeError, OSError, RuntimeError, ValueError) as error:
            queued["processing_status"] = "failed"
            queued["processing_error"] = str(error)
            update_whatsapp_message(message.message_id, "failed", error=str(error))
            safe_send_whatsapp_text(
                message.sender_id,
                say(resolve_reply_language(message.text), "text_failed"),
                message.message_id,
            )
        return

    contact = get_whatsapp_contact(message.sender_id)
    conversation_id = f"whatsapp:{_phone_digits(message.sender_id)}"
    saved_session = get_chat_session(conversation_id)
    preference = (contact or {}).get("language")
    party_language = None
    if preference is None and contact and contact.get("party_name"):
        party_language = _party_language(contact["party_name"], get_party_languages())
    language = resolve_reply_language(
        message.text,
        (saved_session or {}).get("language"),
        party_language,
        preference=preference,
    )
    if contact is None or contact["status"] != "active":
        reason = say(language, "unknown_sender")
        queued["processing_status"] = "held_unknown_sender"
        queued["processing_reason"] = reason
        update_whatsapp_message(
            message.message_id,
            "held_unknown_sender",
            error=reason,
        )
        safe_send_whatsapp_text(message.sender_id, reason, message.message_id)
        return

    if provider == "twilio":
        provider_ready = bool(settings.twilio_account_sid and settings.twilio_auth_token)
    elif provider == "evolution":
        provider_ready = bool(
            settings.evolution_base_url and settings.evolution_api_key
        )
    elif provider == "waha":
        provider_ready = bool(settings.waha_base_url)
    else:
        provider_ready = bool(settings.whatsapp_access_token)
    if not provider_ready:
        queued["processing_status"] = "waiting_for_access_token"
        update_whatsapp_message(message.message_id, "waiting_for_access_token")
        return

    route = route_inbound_message(message)
    if route != "invoice" or not message.media_id:
        queued["processing_status"] = "held"
        queued["processing_reason"] = "Only image and document invoice messages are auto-processed."
        update_whatsapp_message(
            message.message_id,
            "held",
            error=queued["processing_reason"],
        )
        return

    suffix = ".pdf" if message.message_type == "document" else ".jpg"
    destination = Path("data/media/whatsapp") / f"{message.message_id}{suffix}"
    try:
        safe_send_whatsapp_text(
            message.sender_id,
            say(language, "media_received"),
            message.message_id,
        )
        if provider == "twilio":
            media_path = download_twilio_media(
                message.media_id,
                settings.twilio_account_sid,
                settings.twilio_auth_token,
                destination,
            )
        elif provider == "evolution":
            media_path = download_evolution_media(
                settings.evolution_base_url,
                settings.evolution_api_key or "",
                settings.evolution_instance,
                queued.get("media_key") or {},
                destination,
            )
        elif provider == "waha":
            media_path = download_waha_media(
                settings.waha_base_url,
                settings.waha_api_key,
                settings.waha_session,
                message.media_id or "",
                destination,
            )
        else:
            media_path = download_meta_media(
                message.media_id,
                settings.whatsapp_access_token,
                destination,
                settings.whatsapp_graph_api_version,
            )

        class LocalUpload:
            filename = message.filename or (
                media_path.name.removesuffix(".enc")
            )
            content_type = "application/pdf" if message.message_type == "document" else "image/jpeg"

            async def read(self):
                return read_media(media_path)

        result = await submit_invoice_for_approval(
            LocalUpload(),
            sender_id=message.sender_id,
            language=language,
        )
        queued["processing_status"] = "processed"
        queued["result"] = {
            "run_id": result.get("run_id"),
            "status": result.get("status"),
        }
        update_whatsapp_message(
            message.message_id,
            "processed",
            run_id=result.get("run_id"),
        )
        conversation_id = f"whatsapp:{_phone_digits(message.sender_id)}"
        candidate = result.get("candidate") or {}
        save_chat_session(
            conversation_id,
            {
                "active_supplier_name": candidate.get("supplier_name"),
                "active_supplier_gstin": candidate.get("supplier_gstin"),
                "active_invoice_number": candidate.get("invoice_number"),
                "active_run_id": result.get("run_id"),
                "language": language,
            },
        )
        safe_send_whatsapp_text(
            message.sender_id,
            build_invoice_update(result, language),
            message.message_id,
        )
    except (HTTPException, KeyError, IndexError, TypeError, WhatsAppMediaError, WhatsAppOutboundError, OSError, RuntimeError, ValueError) as error:
        queued["processing_status"] = "failed"
        queued["processing_error"] = str(error)
        update_whatsapp_message(
            message.message_id,
            "failed",
            error=str(error),
        )
        safe_send_whatsapp_text(
            message.sender_id,
            say(language, "media_failed"),
            message.message_id,
        )

_local_env = settings.app_env.casefold() in {"local", "development", "test"}
_docs_enabled = settings.api_docs_enabled or _local_env
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=graph_lifespan,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[host.strip() for host in settings.trusted_hosts.split(",") if host.strip()],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


@app.middleware("http")
async def require_api_key_in_production(request: Request, call_next):
    """Protect the API while leaving provider webhooks to signature checks."""
    if settings.app_env.casefold() in {"local", "development", "test"}:
        return await call_next(request)

    if request.url.path.startswith("/webhook/"):
        return await call_next(request)

    if request.url.path in {"/", "/health", "/docs", "/openapi.json", "/redoc"}:
        return await call_next(request)

    configured_key = settings.api_key
    supplied_key = request.headers.get("x-api-key")
    if not configured_key:
        return JSONResponse(
            status_code=503,
            content={"detail": "API authentication is not configured."},
        )
    if not supplied_key or not secrets.compare_digest(supplied_key, configured_key):
        return JSONResponse(status_code=401, content={"detail": "Invalid API key"})

    return await call_next(request)


@app.get("/webhook/whatsapp", response_class=PlainTextResponse)
def verify_whatsapp_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> str:
    if (
        hub_mode != "subscribe"
        or hub_verify_token != settings.whatsapp_verify_token
        or hub_challenge is None
    ):
        raise HTTPException(status_code=403, detail="Webhook verification failed")
    return hub_challenge


@app.post("/webhook/whatsapp")
async def receive_whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict:
    raw_body = await request.body()
    if not verify_meta_signature(
        raw_body,
        request.headers.get("x-hub-signature-256"),
        settings.whatsapp_app_secret,
    ):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    try:
        payload = await request.json()
        # Meta sends delivery/read/failure callbacks in the same webhook.
        # They contain `statuses` instead of `messages` and must still be
        # acknowledged with 200, otherwise Meta retries them as failures.
        value = payload["entry"][0]["changes"][0]["value"]
        if "statuses" in value and "messages" not in value:
            logger.info("WhatsApp delivery status event: %s", value.get("statuses") or [])
            return {
                "status": "status_event_acknowledged",
                "statuses": len(value.get("statuses") or []),
            }
        message = parse_meta_message(payload)
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if message.message_id in SEEN_WHATSAPP_MESSAGE_IDS:
        return {
            "status": "duplicate",
            "message_id": message.message_id,
        }

    SEEN_WHATSAPP_MESSAGE_IDS.add(message.message_id)
    queued_message = message.model_dump(mode="json")
    queued_message["processing_status"] = "queued"
    WHATSAPP_INBOUND_QUEUE.append(queued_message)
    route = route_inbound_message(message)
    save_whatsapp_message(queued_message, route)
    if settings.whatsapp_auto_process:
        background_tasks.add_task(process_whatsapp_message, message)
    return {
        "status": "accepted",
        "message": message.model_dump(mode="json"),
        "route": route,
    }


@app.post("/webhook/twilio/whatsapp")
async def receive_twilio_whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict:
    form = {key: value for key, value in (await request.form()).items()}
    signature_url = settings.twilio_webhook_url or str(request.url)
    if not verify_twilio_signature(
        signature_url,
        form,
        request.headers.get("x-twilio-signature"),
        settings.twilio_auth_token,
    ):
        raise HTTPException(status_code=401, detail="Invalid Twilio webhook signature")

    try:
        message = parse_twilio_message(form)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if message.message_id in SEEN_WHATSAPP_MESSAGE_IDS:
        return {"status": "duplicate", "message_id": message.message_id}

    SEEN_WHATSAPP_MESSAGE_IDS.add(message.message_id)
    queued_message = message.model_dump(mode="json")
    queued_message["processing_status"] = "queued"
    queued_message["provider"] = "twilio"
    WHATSAPP_INBOUND_QUEUE.append(queued_message)
    route = route_inbound_message(message)
    save_whatsapp_message(queued_message, route)
    if settings.whatsapp_auto_process:
        background_tasks.add_task(process_whatsapp_message, message)
    return {
        "status": "accepted",
        "message": message.model_dump(mode="json"),
        "route": route,
    }


@app.post("/webhook/evolution/{secret}")
async def receive_evolution_webhook(
    secret: str,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict:
    """Receive normalized events from a WHATSAPP-BUSINESS Evolution instance."""
    if not verify_evolution_secret(secret, settings.evolution_webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid Evolution webhook secret")

    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    message = parse_evolution_event(payload)
    if message is None:
        return {"status": "ignored"}

    if message.message_id in SEEN_WHATSAPP_MESSAGE_IDS:
        return {"status": "duplicate", "message_id": message.message_id}

    SEEN_WHATSAPP_MESSAGE_IDS.add(message.message_id)
    queued_message = message.model_dump(mode="json")
    queued_message["processing_status"] = "queued"
    queued_message["provider"] = "evolution"
    media_key = evolution_media_key(payload)
    if media_key is not None:
        queued_message["media_key"] = media_key
    WHATSAPP_INBOUND_QUEUE.append(queued_message)
    route = route_inbound_message(message)
    save_whatsapp_message(queued_message, route)
    if settings.whatsapp_auto_process:
        background_tasks.add_task(process_whatsapp_message, message)
    return {
        "status": "accepted",
        "message": message.model_dump(mode="json"),
        "route": route,
    }


@app.post("/webhook/waha/{secret}")
async def receive_waha_webhook(
    secret: str,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict:
    """Receive events from a self-hosted WAHA instance (unofficial fallback)."""
    if not verify_waha_secret(secret, settings.waha_webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid WAHA webhook secret")

    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    message = parse_waha_event(payload)
    if message is None:
        return {"status": "ignored"}

    if message.message_id in SEEN_WHATSAPP_MESSAGE_IDS:
        return {"status": "duplicate", "message_id": message.message_id}

    SEEN_WHATSAPP_MESSAGE_IDS.add(message.message_id)
    queued_message = message.model_dump(mode="json")
    queued_message["processing_status"] = "queued"
    queued_message["provider"] = "waha"
    WHATSAPP_INBOUND_QUEUE.append(queued_message)
    route = route_inbound_message(message)
    save_whatsapp_message(queued_message, route)
    if settings.whatsapp_auto_process:
        background_tasks.add_task(process_whatsapp_message, message)
    return {
        "status": "accepted",
        "message": message.model_dump(mode="json"),
        "route": route,
    }


@app.get("/dev/whatsapp/inbox")
def list_dev_whatsapp_inbox() -> dict:
    return {"messages": get_whatsapp_messages()}


@app.get("/dev/whatsapp/contacts")
def list_dev_whatsapp_contacts() -> dict:
    return {"contacts": get_whatsapp_contacts()}


def require_demo_endpoints() -> None:
    """Allow dashboard demo routes locally, or anywhere DEMO_ENDPOINTS_ENABLED is set."""
    if settings.app_env != "local" and not settings.demo_endpoints_enabled:
        raise HTTPException(status_code=404, detail="Development endpoint is disabled")


@app.post("/dev/chat/simulate")
def simulate_dashboard_chat(payload: dict) -> dict:
    """Return a live-data conversational reply for the dashboard demo."""
    require_demo_endpoints()

    text = str(payload.get("message", "")).strip()
    if not text:
        raise HTTPException(status_code=400, detail="message must not be empty")

    normalized = text.casefold()
    conversation_id = "simulator:" + str(payload.get("conversation_id") or "default")[:64]
    session = get_chat_session(conversation_id)
    language_hint = str(payload.get("language") or "") or None
    preference = language_hint.lower() if language_hint else (session or {}).get("language")
    language = resolve_reply_language(
        text, (session or {}).get("language"), preference=preference
    )
    chat_payload = dict(payload)

    # Keep the dashboard's Vendor Simulator consistent with the live WhatsApp
    # onboarding flow. Previously START fell through to the generic greeting.
    try:
        onboarding = get_whatsapp_onboarding(conversation_id)
    except Exception:  # simulator chat should remain usable while DB is offline
        onboarding = None
    if normalized == "start":
        save_whatsapp_onboarding(conversation_id, "awaiting_language")
        return {
            "user_message": text,
            "reply": language_menu(),
            "language": language,
            "intent": "onboarding",
            "data": {"stage": "awaiting_language"},
        }
    if onboarding and onboarding["state"] == "awaiting_start":
        save_whatsapp_onboarding(conversation_id, "awaiting_language")
        return {
            "user_message": text,
            "reply": language_menu(),
            "language": language,
            "intent": "onboarding",
            "data": {"stage": "awaiting_language"},
        }
    if onboarding and onboarding["state"] == "awaiting_language":
        choice = parse_language_option(text)
        if choice is None:
            return {
                "user_message": text,
                "reply": say(language, "invalid_language_choice") + "\n\n" + language_menu(),
                "language": language,
                "intent": "onboarding",
                "data": {"stage": "awaiting_language"},
            }
        save_whatsapp_onboarding(
            conversation_id, "awaiting_business_name", language=choice
        )
        save_chat_session(conversation_id, {"language": choice})
        return {
            "user_message": text,
            "reply": say(choice, "ask_name"),
            "language": choice,
            "intent": "onboarding",
            "data": {"stage": "awaiting_business_name", "language": choice},
        }
    if onboarding and onboarding["state"] == "awaiting_business_name":
        save_whatsapp_onboarding(conversation_id, "awaiting_gstin", party_name=text)
        onboarding_language = (
            onboarding.get("language")
            or (session or {}).get("language")
            or "english"
        )
        return {
            "user_message": text,
            "reply": say(onboarding_language, "ask_gstin"),
            "language": onboarding_language,
            "intent": "onboarding",
            "data": {"stage": "awaiting_gstin", "party_name": text},
        }
    if onboarding and onboarding["state"] == "awaiting_gstin":
        onboarding_language = (
            onboarding.get("language")
            or (session or {}).get("language")
            or "english"
        )
        gstin = re.sub(r"\s+", "", text).upper()
        if not re.fullmatch(r"[0-9A-Z]{15}", gstin):
            return {
                "user_message": text,
                "reply": say(onboarding_language, "invalid_gstin"),
                "language": onboarding_language,
                "intent": "onboarding",
                "data": {"stage": "awaiting_gstin", "party_name": onboarding.get("party_name")},
            }
        party_name = onboarding.get("party_name") or "Vendor"
        register_party_from_chat(party_name, gstin, onboarding_language)
        safe_refresh_party_embedding(party_name)
        delete_whatsapp_onboarding(conversation_id)
        save_chat_session(
            conversation_id,
            {
                "active_supplier_name": party_name,
                "active_supplier_gstin": gstin,
                "language": onboarding_language,
            },
        )
        return {
            "user_message": text,
            "reply": say(onboarding_language, "onboarded", name=party_name),
            "language": onboarding_language,
            "intent": "onboarding",
            "data": {"stage": "complete", "party_name": party_name, "gstin": gstin},
        }
    pending_intent, _ = pending_from_session(session)
    pending_reply = _answer_pending_dialogue(conversation_id, session, text, language)
    if pending_reply is not None:
        return {
            "user_message": text,
            "reply": pending_reply,
            "language": language,
            "intent": pending_intent or "follow_up",
        }
    supplier_context = resolve_supplier_context(text)
    if not supplier_context and session and session.get("active_supplier_name"):
        supplier_context = resolve_supplier_context(session["active_supplier_name"])
    if supplier_context:
        chat_payload["supplier_context"] = supplier_context
        if supplier_context.get("latest_invoice_number"):
            # An explicit supplier mention wins over the last uploaded invoice
            # focus, so "Sharma ka payment?" cannot accidentally answer for
            # the more recently uploaded Gupta invoice.
            chat_payload["invoice_number"] = supplier_context["latest_invoice_number"]
    if not chat_payload.get("invoice_number") and session and session.get("active_invoice_number"):
        chat_payload["invoice_number"] = session["active_invoice_number"]
    if not chat_payload.get("run_id") and session and session.get("active_run_id"):
        chat_payload["run_id"] = session["active_run_id"]
    if supplier_context and supplier_context.get("latest_run_id"):
        chat_payload["run_id"] = supplier_context["latest_run_id"]

    def remember_session() -> None:
        resolved = supplier_context if supplier_context and not supplier_context.get("ambiguous") else {}
        save_chat_session(
            conversation_id,
            {
                "active_supplier_name": resolved.get("supplier_name") or (session or {}).get("active_supplier_name"),
                "active_supplier_gstin": resolved.get("supplier_gstin") or (session or {}).get("active_supplier_gstin"),
                "active_invoice_number": chat_payload.get("invoice_number") or (session or {}).get("active_invoice_number"),
                "active_run_id": chat_payload.get("run_id") or (session or {}).get("active_run_id"),
                "language": language,
            },
        )
    setup = handle_tally_setup_text(conversation_id, text, "chat_operator", language_hint)
    if setup is not None:
        remember_session()
        return {"user_message": text, "reply": setup["reply"], "language": setup["language"], "intent": setup["intent"], "data": setup["data"]}
    language_command = parse_language_command(text)
    if language_command is not None:
        language = language_command
        remember_session()
        return {
            "user_message": text,
            "reply": say(
                language,
                "language_switched",
                language_label=LANGUAGE_LABELS.get(language, language.title()),
            ),
            "language": language,
            "intent": "language",
            "data": {"language": language},
        }
    pending = get_pending_approval_runs()
    if normalized in {"hi", "hello", "hey", "namaste"}:
        reply = conversational_greeting(language)
    elif normalized in {"help", "menu", "options"}:
        reply = conversational_help(language)
    elif is_language_menu_request(text):
        save_chat_session(conversation_id, with_pending("language", {}))
        reply = language_menu()
    elif is_vendor_registration_request(normalized):
        reply, data = register_vendor_from_run(chat_payload.get("run_id"), language)
        remember_session()
        return {
            "user_message": text,
            "reply": reply,
            "language": language,
            "intent": "vendor_registration",
            "data": data,
        }
    elif (intent := detect_chat_intent(normalized)) is not None:
        reply, data = answer_chat_intent(intent, chat_payload, language)
        if intent == "payment_reminder":
            _remember_reminder_pending(conversation_id, data)
        remember_session()
        return {
            "user_message": text,
            "reply": reply,
            "language": language,
            "intent": intent,
            "data": data,
        }
    elif supplier_context:
        reply, data = answer_supplier_context(supplier_context, language)
        if supplier_context.get("ambiguous"):
            save_chat_session(
                conversation_id,
                with_pending(
                    "supplier_lookup",
                    {"intent": "supplier_context"},
                    last_intent="supplier_context",
                ),
            )
        remember_session()
        return {
            "user_message": text,
            "reply": reply,
            "language": language,
            "intent": "supplier_context",
            "data": data,
        }
    elif normalized in {"pending", "status", "my invoices", "review queue"} or "pending" in normalized or "status" in normalized:
        items = [
            {
                "invoice_number": item.get("candidate", {}).get("invoice_number", "Unknown"),
                "supplier": item.get("candidate", {}).get("supplier_name", "Unknown supplier"),
                "total_amount": str(item.get("candidate", {}).get("total_amount", "unknown")),
                "status": item.get("status"),
            }
            for item in pending[:5]
        ]
        fallback = conversational_pending(language, items)
        reply = generate_invoice_reply(
            {"event": "pending_invoice_list", "invoices": items},
            language,
            fallback,
        )
    elif "invoice" in normalized or "bill" in normalized:
        reply = conversational_invoice_prompt(language)
    else:
        reply = conversational_unknown(language)

    remember_session()
    return {"user_message": text, "reply": reply, "language": language}


def answer_chat_intent(intent: str, payload: dict, language: str) -> tuple[str, dict]:
    """Answer simulator questions from database rows instead of model output."""
    if intent == "period_report":
        period = parse_report_period(str(payload.get("message", ""))) or "monthly"
        return answer_period_report(period, language)
    if intent == "payment_reminder":
        invoice_number = resolve_invoice_number(str(payload.get("message", "")), payload)
        result = prepare_collection_reminder(
            invoice_number,
            translator=translate_text if enrichments_enabled() else None,
        )
        return answer_collection_reminder(result, language)
    if intent == "vendor_report":
        run_id = payload.get("run_id")
        run = get_approval_run_detail(str(run_id)) if run_id else None
        if run is None:
            held = list_approval_runs(status="held", limit=1)
            run = held[0] if held else None
        if run is None:
            pending = get_pending_approval_runs()
            run = pending[0] if pending else None
        return answer_vendor_report(run, language)
    if intent == "unmatched_payments":
        return answer_unmatched_payments(list_payments(), language)
    if intent == "payment_status":
        invoice_number = payload.get("invoice_number") or None
        invoice_total = payload.get("invoice_total")
        if invoice_number and invoice_total is None:
            ledger_row = next(
                (
                    invoice
                    for invoice in list_posted_invoices()
                    if (invoice["invoice_number"] or "").upper() == str(invoice_number).upper()
                ),
                None,
            )
            invoice_total = ledger_row["total_amount"] if ledger_row else None
        return answer_payment_status(
            invoice_number,
            invoice_total,
            list_payments(),
            get_pending_reminder_drafts(),
            language,
        )
    if intent == "explain_invoice":
        run_id = payload.get("run_id")
        run = get_approval_run_detail(str(run_id)) if run_id else None
        if run is None or run.get("status") in {"posted", "rejected"}:
            exceptions = []
            for status in ("held", "needs_approval", "rejected"):
                exceptions.extend(list_approval_runs(status=status, limit=5))
            exceptions.sort(
                key=lambda item: item.get("created_at") or "", reverse=True
            )
            if exceptions:
                detail = get_approval_run_detail(exceptions[0]["run_id"])
                if detail is not None:
                    run = detail
        return answer_explain_invoice(run, language)
    return answer_today_activity(list_approval_runs(), list_payments(), language)


def resolve_supplier_context(text: str) -> dict | None:
    """Resolve a supplier mentioned in chat from persisted invoice history."""
    normalized = tally_supplier_key(text)
    if not normalized:
        return None

    # Generic business words must not create a false context match. For
    # example, "BluePeak Office Supplies" must not resolve to an old vendor
    # named "Demo Supplies Ltd." merely because both contain "supplies".
    generic_supplier_tokens = {
        "and", "co", "company", "corp", "corporation", "inc", "industries",
        "industry", "limited", "llc", "llp", "ltd", "mart", "office",
        "private", "pvt", "shop", "store", "supplies", "supply", "traders",
        "trading",
    }
    input_tokens = {
        token
        for token in normalized.split()
        if len(token) >= 4 and token not in generic_supplier_tokens
    }

    runs = list_approval_runs(limit=500)
    candidates: dict[str, dict] = {}
    for run in runs:
        candidate = run.get("candidate") or {}
        name = str(candidate.get("supplier_name") or candidate.get("supplier") or "").strip()
        if not name:
            continue
        supplier_normalized = tally_supplier_key(name)
        supplier_tokens = {
            token
            for token in supplier_normalized.split()
            if len(token) >= 4 and token not in generic_supplier_tokens
        }
        if supplier_normalized in normalized or supplier_tokens & input_tokens:
            candidates.setdefault(
                supplier_normalized,
                {"supplier_name": name, "supplier_gstin": candidate.get("supplier_gstin"), "runs": []},
            )["runs"].append(run)

    if not candidates:
        return None
    if len(candidates) > 1:
        return {"ambiguous": True, "matches": [item["supplier_name"] for item in candidates.values()]}

    context = next(iter(candidates.values()))
    invoices: dict[str, dict] = {}
    for run in context["runs"]:
        candidate = run.get("candidate") or {}
        number = str(candidate.get("invoice_number") or "").strip()
        if not number:
            continue
        invoices.setdefault(
            number.upper(),
            {
                "invoice_number": number,
                "run_id": run.get("run_id"),
                "status": run.get("status"),
                "total_amount": candidate.get("total_amount"),
                "amount_received": "0.00",
                "amount_due": candidate.get("total_amount"),
            },
        )

    payments = list_payments(limit=500)
    for payment in payments:
        number = str(payment.get("matched_invoice_number") or "").upper()
        if number not in invoices:
            continue
        try:
            received = Decimal(str(invoices[number]["amount_received"])) + Decimal(str(payment.get("amount") or 0))
            total = Decimal(str(invoices[number].get("total_amount") or 0))
            invoices[number]["amount_received"] = f"{received:.2f}"
            invoices[number]["amount_due"] = f"{max(total - received, Decimal(0)):.2f}"
        except (InvalidOperation, TypeError, ValueError):
            continue

    ordered = sorted(invoices.values(), key=lambda item: item["invoice_number"], reverse=True)
    context.update(
        {
            "invoices": ordered,
            "latest_invoice_number": ordered[0]["invoice_number"] if ordered else None,
            "latest_run_id": ordered[0].get("run_id") if ordered else None,
        }
    )
    return context


@app.post("/dev/chat/simulate/upload")
async def simulate_dashboard_upload(
    file: UploadFile = File(...),
    conversation_id: str = Query(default="default"),
) -> dict:
    """Process a demo attachment through the real invoice or voice pipeline."""
    filename = file.filename or "attachment"
    suffix = Path(filename).suffix.lower()
    if suffix in {".ogg", ".opus", ".wav", ".mp3", ".m4a"}:
        destination = Path("data/media/chat") / f"{uuid4()}{suffix}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination = write_media(destination, await file.read())
        return await run_in_threadpool(process_voice_note, destination, filename)

    try:
        result = await submit_invoice_for_approval(file)
    except HTTPException:
        raise
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    saved_session = get_chat_session("simulator:" + conversation_id[:64])
    language = resolve_reply_language(None, (saved_session or {}).get("language"))
    candidate = result.get("candidate") or {}
    save_chat_session(
        "simulator:" + conversation_id[:64],
        {
            "active_supplier_name": candidate.get("supplier_name"),
            "active_supplier_gstin": candidate.get("supplier_gstin"),
            "active_invoice_number": candidate.get("invoice_number"),
            "active_run_id": result.get("run_id"),
            "language": language,
        },
    )
    reply = await run_in_threadpool(build_invoice_update, result, language)
    return {
        "filename": filename,
        "message": f"Uploaded {filename}",
        "reply": reply,
        "language": language,
        "type": "invoice",
        "result": result,
    }


def process_voice_note(destination: Path, filename: str) -> dict:
    try:
        normalized_audio = normalize_voice_note(destination, Path("data/media/voice"))
        transcript = transcribe_voice_note(normalized_audio)
    except (VoiceNoteError, TranscriptionError) as error:
        raise HTTPException(status_code=502, detail=f"Voice note could not be processed: {error}") from error
    language = detect_reply_language(transcript)
    fallback = f"I heard: {transcript}"
    # A transcript is user text; screen it before it goes into a model prompt.
    if not check_inbound_safety(transcript).safe:
        reply = say(language, "voice_unsafe")
    else:
        reply = generate_invoice_reply(
            {"event": "voice_note_received", "transcript": transcript},
            language,
            fallback,
        )
    return {"filename": filename, "message": transcript, "reply": reply, "language": language, "type": "voice"}


@app.post("/dev/whatsapp/send-test")
def send_dev_whatsapp_test(payload: dict) -> dict:
    """Send one text through the real Meta configuration while debugging locally."""
    if settings.app_env != "local":
        raise HTTPException(status_code=404, detail="Development endpoint is disabled")

    recipient = str(payload.get("phone_number", "")).strip()
    text = str(payload.get("message", "LedgerFlow outbound test")).strip()
    if not recipient.isdigit():
        raise HTTPException(status_code=400, detail="phone_number must contain digits only")
    if not text:
        raise HTTPException(status_code=400, detail="message must not be empty")

    try:
        response = send_whatsapp_text(recipient, text)
    except WhatsAppOutboundError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return {"status": "submitted", "meta_response": response}


@app.post("/dev/whatsapp/contacts")
def register_dev_whatsapp_contact(payload: dict) -> dict:
    phone_number = str(payload.get("phone_number", "")).strip()
    if not phone_number.isdigit():
        raise HTTPException(status_code=400, detail="phone_number must contain digits only")
    party_name = payload.get("party_name")
    save_whatsapp_contact(phone_number, party_name, payload.get("gstin"), payload.get("email"))
    return {"status": "registered", "contact": get_whatsapp_contact(phone_number)}


@app.post("/dev/whatsapp/process")
async def process_dev_whatsapp_message(payload: dict) -> dict:
    message_id = payload.get("message_id")
    queued = next(
        (item for item in WHATSAPP_INBOUND_QUEUE if item["message_id"] == message_id),
        None,
    )
    if queued is None:
        raise HTTPException(status_code=404, detail="Message is not in the dev inbox")

    media_path = payload.get("storage_path")
    if not media_path:
        raise HTTPException(status_code=400, detail="storage_path is required")

    path = Path(media_path)
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Media file not found: {path}")

    route = route_inbound_message(InboundMessage(**queued))
    if route not in {"invoice", "voice"}:
        return {
            "status": "held",
            "message_id": message_id,
            "route": route,
            "reason": "This message type has no processing pipeline yet.",
        }

    class LocalUpload:
        filename = payload.get("filename") or path.name
        content_type = payload.get("mime_type") or "application/octet-stream"

        async def read(self):
            return path.read_bytes()

    if route == "voice":
        normalized_audio = normalize_voice_note(path, Path("data/media/voice"))
        transcript = transcribe_voice_note(normalized_audio)
        return {
            "status": "processed",
            "message_id": message_id,
            "route": route,
            "transcript": transcript,
            "language": detect_reply_language(transcript),
        }

    if path.suffix.lower() == ".csv":
        result = await submit_payments_for_matching(LocalUpload())
    else:
        result = await submit_invoice_for_approval(
            LocalUpload(),
            sender_id=queued["sender_id"],
        )

    return {
        "status": "processed",
        "message_id": message_id,
        "route": route,
        "result": result,
    }


@app.post("/dev/whatsapp/approval-reply")
def process_dev_whatsapp_approval_reply(payload: dict) -> dict:
    try:
        approval_id, decision = parse_approval_reply(payload)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if approval_id.startswith("reminder-"):
        try:
            reminder_id = int(approval_id.removeprefix("reminder-"))
        except ValueError as error:
            raise HTTPException(status_code=400, detail="Invalid reminder approval ID") from error

        result = (
            approve_reminder(reminder_id)
            if decision == "approve"
            else reject_reminder(reminder_id)
        )
        return {"decision": decision, "result": result}

    if approval_id.startswith("invoice-"):
        run_id = approval_id.removeprefix("invoice-")
        result = (
            approve_fake_invoice(run_id)
            if decision == "approve"
            else reject_fake_invoice(run_id)
        )
        return {"decision": decision, "result": result}

    raise HTTPException(status_code=400, detail="Unsupported approval ID")


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": settings.app_name,
        "status": "running",
    }


@app.get("/health")
def health() -> dict[str, str]:
    database_status = "ok" if check_database() else "unavailable"
    overall_status = "ok" if database_status == "ok" else "degraded"

    return {
        "status": overall_status,
        "database": database_status,
    }


@app.post("/runs/fake-invoice")
def create_fake_invoice_run() -> dict:
    run_id = str(uuid4())
    fake_input = NormalizedInput(
        source_type="pdf",
        filename="fake_invoice_demo.pdf",
        mime_type="application/pdf",
        storage_path="data/media/fake_invoice_demo.pdf",
        received_at=datetime.now(UTC),
    )
    candidate = extract_invoice(fake_input).model_dump(mode="json")
    config = {"configurable": {"thread_id": run_id}}
    result = app.state.invoice_graph.invoke(
        {"run_id": run_id, "candidate": candidate},
        config,
    )
    save_approval_run(run_id, result["candidate"])

    return {
        "run_id": run_id,
        "status": "needs_approval",
        "candidate": result["candidate"],
        "next_action": f"/runs/{run_id}/approve",
    }


@app.post("/runs/{run_id}/approve")
def approve_fake_invoice(run_id: str, override: bool = Query(default=False)) -> dict:
    approval_run = get_approval_run(run_id)
    if approval_run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    if approval_run["status"] not in {"needs_approval", "held"}:
        raise HTTPException(
            status_code=409,
            detail=f"Run is already {approval_run['status']}",
        )

    if approval_run["status"] == "held" and not override:
        raise HTTPException(
            status_code=409,
            detail="This invoice is held by validation rules. Use an explicit override to approve it.",
        )

    stored_hash = approval_run.get("candidate_hash")
    stored_hmac = approval_run.get("candidate_hmac")
    if stored_hmac:
        if not verify_candidate_hmac(approval_run["candidate"], stored_hmac):
            raise HTTPException(
                status_code=409,
                detail="This approval is stale: the invoice changed after it was queued. Review the updated invoice and approve again.",
            )
    elif stored_hash and stored_hash != candidate_hash(approval_run["candidate"]):
        raise HTTPException(
            status_code=409,
            detail="This approval is stale: the invoice changed after it was queued. Review the updated invoice and approve again.",
        )

    try:
        config = {"configurable": {"thread_id": run_id}}
        if approval_run["status"] == "held":
            app.state.invoice_graph.invoke(
                {"run_id": run_id, "candidate": approval_run["candidate"]},
                config,
            )
        result = app.state.invoice_graph.invoke(
            Command(
                update={
                    "run_id": run_id,
                    "candidate": approval_run["candidate"],
                },
                resume={"approved": True},
            ),
            config,
        )
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    posted_run = get_approval_run(run_id)
    if posted_run is None or posted_run["status"] != "posted":
        raise HTTPException(
            status_code=500,
            detail="Ledger posting completed without updating the approval run.",
        )

    auto_export = None
    if settings.tally_auto_export:
        try:
            auto_export = create_tally(run_id, "xml")
        except TallyExportAlreadyExists as error:
            auto_export = {
                "status": "skipped",
                "reason": "Already exported to TallyPrime.",
                "exports": error.exports,
            }
        except TallyExportBlocked as error:
            auto_export = {
                "status": "blocked",
                "blockers": error.eligibility.blockers,
            }
        except TallyExportNotFound as error:
            auto_export = {"status": "skipped", "reason": str(error)}

    return {
        "run_id": run_id,
        "status": result.get("status", "posted"),
        "candidate": approval_run["candidate"],
        "auto_export": auto_export,
    }


@app.post("/runs/{run_id}/reject")
def reject_fake_invoice(run_id: str) -> dict:
    approval_run = get_approval_run(run_id)
    if approval_run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    if approval_run["status"] not in {"needs_approval", "held"}:
        raise HTTPException(
            status_code=409,
            detail=f"Run is already {approval_run['status']}",
        )

    try:
        result = app.state.invoice_graph.invoke(
            Command(
                update={
                    "run_id": run_id,
                    "candidate": approval_run["candidate"],
                },
                resume={"approved": False},
            ),
            {"configurable": {"thread_id": run_id}},
        )
        mark_approval_run_rejected(run_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return {
        "run_id": run_id,
        "status": result.get("status", "rejected"),
        "candidate": approval_run["candidate"],
    }


@app.get("/runs/pending")
def list_pending_runs() -> dict:
    return {"runs": get_pending_approval_runs()}


@app.get("/approvals/pending")
def list_pending_approvals() -> dict:
    invoice_approvals = [
        {
            "kind": "invoice",
            **approval,
            "next_action": f"/runs/{approval['run_id']}/approve",
        }
        for approval in get_pending_approval_runs()
    ]
    reminder_approvals = [
        {"kind": "payment_reminder", **reminder}
        for reminder in get_pending_reminder_drafts()
    ]

    return {
        "approvals": invoice_approvals + reminder_approvals,
    }


@app.post("/dev/approvals/archive-demo")
def archive_demo_approvals() -> dict:
    require_demo_endpoints()
    archived_count = archive_demo_approval_runs()
    return {
        "status": "archived",
        "archived_count": archived_count,
        "message": "Demo approval runs were archived without deleting audit history.",
    }

@app.post("/inputs/invoice")
async def upload_invoice(file: UploadFile = File(...)) -> dict:  # noqa: B008
    content = await file.read()

    try:
        normalized_input = store_upload(
            filename=file.filename,
            content_type=file.content_type,
            content=content,
        )
    except UploadValidationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    return normalized_input.model_dump(mode="json")

@app.post("/inputs/invoice/extract")
async def upload_and_extract_invoice(
    file: UploadFile = File(...),  # noqa: B008
) -> dict:
    content = await file.read()

    try:
        normalized_input = store_upload(
            filename=file.filename or "uploaded-file",
            content_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except UploadValidationError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    candidate, _ = await run_in_threadpool(extract_candidate, normalized_input)

    return {
        "input": normalized_input.model_dump(mode="json"),
        "candidate": candidate.model_dump(mode="json"),
    }


def extract_candidate(normalized_input: NormalizedInput):
    """Extract an invoice with SIE and return (candidate, OCR text or None).

    OCR (Docling) runs first on the original file. For PDFs it covers every
    page, and its text is added to the extraction prompt when there is more
    than one page. The vision model still reads page 1 as an image.
    """
    try:
        if normalized_input.source_type == "photo":
            document_text = ocr_document_text(normalized_input.storage_path, normalized_input.mime_type)
            return extract_invoice_with_sie(normalized_input), document_text
        if normalized_input.source_type == "pdf":
            document_text = ocr_document_text(normalized_input.storage_path, "application/pdf")
            rendered_pages = render_pdf_pages(normalized_input.storage_path)
            first_page_input = normalized_input.model_copy(
                update={
                    "source_type": "photo",
                    "filename": rendered_pages[0].name,
                    "mime_type": "image/png",
                    "storage_path": str(rendered_pages[0]),
                }
            )
            candidate = extract_invoice_with_sie(
                first_page_input,
                document_text=document_text,
                page_count=len(rendered_pages),
            )
            return candidate, document_text
        return extract_invoice(normalized_input), None
    except (RuntimeError, ValueError, TypeError, KeyError, IndexError, OSError) as error:
        # SIEUnavailableError is a RuntimeError, so SIE outages land here too.
        raise HTTPException(
            status_code=502,
            detail=f"Invoice extraction failed: {error}",
        ) from error


def safe_rerank(description, candidates):
    """Reranker for the HSN rule; returns None (keep retrieval order) when SIE is down."""
    if not enrichments_enabled():
        return None
    try:
        return rerank_hsn_candidates(description, candidates)
    except (SIEUnavailableError, KeyError, IndexError, TypeError, ValueError) as error:
        logger.warning("HSN rerank skipped: %s", error)
        return None


def safe_hsn_vector_search(description: str, top_k: int = 5):
    """Retrieve HSN candidates from pgvector; None falls back to the catalogue."""
    if not enrichments_enabled():
        return None
    try:
        vectors = embed_texts([description], is_query=True)
        if vectors is None:
            return None
        rows = search_hsn_codes(vectors[0].tolist(), limit=top_k)
    except (
        SIEUnavailableError,
        psycopg.Error,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OSError,
    ) as error:
        logger.warning("HSN vector search skipped: %s", error)
        return None
    if not rows:
        return None
    return [
        HSNCandidate(
            code=row["code"],
            description=row["description"],
            score=row["score"],
            source="pgvector",
        )
        for row in rows
    ]


def safe_party_vector_search(party_name: str, top_k: int = 5):
    """Retrieve party candidates from pgvector; None falls back to similarity."""
    if not enrichments_enabled():
        return None
    try:
        vectors = embed_texts([party_name], is_query=True)
        if vectors is None:
            return None
        rows = search_party_embeddings(vectors[0].tolist(), limit=top_k)
    except (
        SIEUnavailableError,
        psycopg.Error,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OSError,
    ) as error:
        logger.warning("Party vector search skipped: %s", error)
        return None
    if not rows:
        return None
    return [
        PartyCandidate(name=row["party_name"], score=row["score"]) for row in rows
    ]


def safe_refresh_party_embedding(party_name: str | None) -> None:
    """Refresh a party's embedding after registration; best effort."""
    if not party_name or not enrichments_enabled():
        return
    try:
        vectors = embed_texts([party_name], is_query=False)
        if vectors is None:
            return
        upsert_party_embedding(party_name, vectors[0].tolist(), model("embedding"))
    except (
        SIEUnavailableError,
        psycopg.Error,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OSError,
    ) as error:
        logger.warning("Party embedding refresh skipped: %s", error)

@app.post("/inputs/invoice/submit")
async def submit_invoice_for_approval(
    file: UploadFile = File(...),  # noqa: B008
    sender_id: str | None = None,
    language: str | None = None,
) -> dict:
    content = await file.read()
    return await run_in_threadpool(
        process_invoice_upload,
        file.filename or "uploaded-file",
        file.content_type or "application/octet-stream",
        content,
        sender_id,
        language,
    )


def process_invoice_upload(
    filename: str,
    content_type: str,
    content: bytes,
    sender_id: str | None = None,
    language: str | None = None,
) -> dict:
    """Store, extract, validate, and queue an invoice. Runs in a worker thread
    because every SIE call is a blocking HTTP request."""
    try:
        normalized_input = store_upload(
            filename=filename,
            content_type=content_type,
            content=content,
        )
    except UploadValidationError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    candidate, document_text = extract_candidate(normalized_input)
    sie_similarity = similarity_scores if enrichments_enabled() else None

    totals_result = validate_invoice_totals(candidate)
    confidence_result = validate_extraction_confidence(candidate)
    evidence_result = validate_document_evidence(candidate, document_text)
    hsn_result = validate_invoice_hsn(candidate)
    hsn_prediction_result = validate_hsn_predictions(
        candidate,
        reranker=safe_rerank,
        similarity=sie_similarity,
        retrieve=safe_hsn_vector_search,
    )
    gstin_result = validate_gstin_format(candidate)
    gstr_2b_result = validate_mock_gstr_2b(candidate)
    blocked_category_result = validate_blocked_categories(
        candidate,
        classifier=classify_blocked_itc if enrichments_enabled() else None,
    )
    duplicate_result = validate_duplicate_invoice(
        candidate,
        [ExistingInvoice(**invoice) for invoice in get_existing_invoice_keys()],
    )
    party_match = match_party(
        party_name=candidate.supplier_name,
        known_parties=get_party_names(),
        similarity=sie_similarity,
        retrieve=safe_party_vector_search,
    )

    all_rules_pass = (
        totals_result.status == "pass"
        and confidence_result.status == "pass"
        and (evidence_result is None or evidence_result.status == "pass")
        and hsn_result.status == "pass"
        and hsn_prediction_result.status == "pass"
        and gstin_result.status == "pass"
        and gstr_2b_result.status == "pass"
        and blocked_category_result.status == "pass"
        and duplicate_result.status == "pass"
        and party_match.status == "matched"
    )

    run_status = (
        "needs_approval"
        if all_rules_pass
        else "held"
    )

    run_id = str(uuid4())

    rule_results = [
        totals_result.model_dump(mode="json"),
        confidence_result.model_dump(mode="json"),
        *([evidence_result.model_dump(mode="json")] if evidence_result else []),
        hsn_result.model_dump(mode="json"),
        hsn_prediction_result.model_dump(mode="json"),
        gstin_result.model_dump(mode="json"),
        gstr_2b_result.model_dump(mode="json"),
        blocked_category_result.model_dump(mode="json"),
        duplicate_result.model_dump(mode="json"),
        party_match.model_dump(mode="json"),
    ]

    save_approval_run(
        run_id=run_id,
        candidate=candidate.model_dump(mode="json"),
        status=run_status,
        rule_results=rule_results,
        sender_id=sender_id,
    )

    if run_status == "needs_approval":
        app.state.invoice_graph.invoke(
            {
                "run_id": run_id,
                "candidate": candidate.model_dump(mode="json"),
            },
            {"configurable": {"thread_id": run_id}},
        )

    if run_status == "needs_approval" and sender_id:
        summary = say(
            language or "english",
            "approval_ready",
            number=candidate.invoice_number,
            supplier=candidate.supplier_name,
            total=candidate.total_amount,
        )
        try:
            prompt = build_text_approval_prompt(f"invoice-{run_id}", summary)
        except WhatsAppOutboundError:
            prompt = None
        if prompt:
            safe_send_whatsapp_text(sender_id, prompt)

    return {
        "run_id": run_id,
        "status": run_status,
        "rule_result": totals_result.model_dump(mode="json"),
        "rule_results": rule_results,
        "party_match": party_match.model_dump(mode="json"),
        "input": normalized_input.model_dump(mode="json"),
        "candidate": candidate.model_dump(mode="json"),
        "next_action": f"/runs/{run_id}/approve",
    }


@app.post("/inputs/payments/submit")
async def submit_payments_for_matching(file: UploadFile = File(...)) -> dict:  # noqa: B008
    content = await file.read()
    return await run_in_threadpool(process_payment_upload, content)


def _party_language(payer_name: str, languages: dict[str, str]) -> str:
    wanted = " ".join(payer_name.lower().replace("&", "and").split())
    for name, language in languages.items():
        if " ".join(name.lower().replace("&", "and").split()) == wanted:
            return language or "english"
    return "english"


def process_payment_upload(content: bytes) -> dict:
    """Parse, match, and record payments. Runs in a worker thread (SIE calls block)."""
    try:
        payments = parse_payment_csv(content)
    except PaymentCsvValidationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    open_invoices = [
        OpenInvoice(**invoice)
        for invoice in get_open_invoices()
    ]
    use_sie = enrichments_enabled()
    # Only ask SIE for references when the regex found none in the narration.
    extra_references = (
        {
            payment.utr: invoice_references(payment.narration)
            for payment in payments
            if not referenced_invoice_numbers(payment)
        }
        if use_sie
        else {}
    )
    matches = match_payments(
        payments,
        open_invoices,
        extra_references=extra_references,
        payer_similarity=similarity_scores if use_sie else None,
    )
    party_languages = get_party_languages()
    results = []

    for payment, match in zip(payments, matches):
        payment_id = save_payment_match(payment, match)
        reminder = build_payment_reminder(
            payment.payer_name,
            match,
            language=_party_language(payment.payer_name, party_languages),
            translator=translate_text if use_sie else None,
        )
        reminder_id = None
        if reminder and match.invoice_number:
            reminder_id = save_reminder_draft(
                payment_id=payment_id,
                invoice_number=match.invoice_number,
                message=reminder,
                payer_name=payment.payer_name,
                amount_received=match.amount_received,
                amount_due=match.amount_due,
                invoice_total=match.invoice_total,
            )

        if reminder_id is not None:
            app.state.invoice_graph.invoke(
                {
                    "run_id": f"reminder-{reminder_id}",
                    "input_type": "payment",
                    "payment": payment.model_dump(mode="json"),
                    "payment_match": match.model_dump(mode="json"),
                    "reminder_id": reminder_id,
                },
                {"configurable": {"thread_id": f"reminder-{reminder_id}"}},
            )

        results.append(
            {
                "payment_id": payment_id,
                "payment": payment.model_dump(mode="json"),
                "match": match.model_dump(mode="json"),
                "reminder_id": reminder_id,
                "next_action": (
                    f"/reminders/{reminder_id}/approve"
                    if reminder_id
                    else None
                ),
            }
        )

    return {"payments": results}


@app.post("/reminders/collection")
def draft_collection_reminder(payload: dict) -> dict:
    """Draft a payment reminder for an approved invoice. Sends nothing until approved."""
    invoice_number = resolve_invoice_number(str(payload.get("invoice_number") or ""), payload)
    result = prepare_collection_reminder(
        invoice_number,
        translator=translate_text if enrichments_enabled() else None,
    )
    reply, _ = answer_collection_reminder(result, str(payload.get("language") or "english"))
    return result | {"reply": reply}


@app.get("/invoices/{invoice_number}/reminders")
def list_invoice_reminders(invoice_number: str) -> dict:
    return {"reminders": get_reminders_for_invoice(invoice_number)}


@app.post("/reminders/{reminder_id}/approve")
def approve_reminder(reminder_id: int) -> dict:
    reminder = get_reminder_draft(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Unknown reminder")
    if reminder["status"] != "needs_approval":
        raise HTTPException(
            status_code=409,
            detail=f"Reminder is already {reminder['status']}",
        )

    try:
        # Partial-payment reminders pause in the LangGraph workflow; collection
        # reminders are drafted in chat and have no graph thread.
        if reminder["reminder_type"] != "collection":
            app.state.invoice_graph.invoke(
                Command(resume={"approved": True}),
                {"configurable": {"thread_id": f"reminder-{reminder_id}"}},
            )
        # The conditional update succeeds once, so a double click cannot send twice.
        mark_reminder_decided(reminder_id, "approved")
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    # Send only now, after the approval is recorded.
    email_sender = None
    if settings.email_send_enabled and settings.smtp_host and settings.email_from:
        email_sender = lambda recipient, message: send_email(
            recipient,
            f"Payment reminder: invoice {reminder.get('invoice_number', '')}",
            message,
            host=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username,
            password=settings.smtp_password,
            sender=settings.email_from,
            use_tls=settings.smtp_use_tls,
        )
    if settings.email_send_enabled:
        delivery = deliver_reminder(
            reminder,
            settings.whatsapp_send_enabled,
            send_whatsapp_text,
            True,
            email_sender,
        )
    else:
        delivery = deliver_reminder(reminder, settings.whatsapp_send_enabled, send_whatsapp_text)
    return {**reminder, "status": delivery["status"], "delivery": delivery}


@app.post("/reminders/{reminder_id}/reject")
def reject_reminder(reminder_id: int) -> dict:
    reminder = get_reminder_draft(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Unknown reminder")
    if reminder["status"] != "needs_approval":
        raise HTTPException(
            status_code=409,
            detail=f"Reminder is already {reminder['status']}",
        )

    try:
        if reminder["reminder_type"] != "collection":
            app.state.invoice_graph.invoke(
                Command(resume={"approved": False}),
                {"configurable": {"thread_id": f"reminder-{reminder_id}"}},
            )
        mark_reminder_decided(reminder_id, "rejected")
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return {**reminder, "status": "rejected"}


# --- Read-only views for the dashboard ------------------------------------
# These routes only read existing tables. They are declared after
# /runs/pending so that path is not captured by /runs/{run_id}.


@app.get("/runs")
def list_runs(
    status: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict:
    if status is not None and status not in APPROVAL_RUN_STATUSES:
        raise HTTPException(status_code=400, detail=f"Unknown run status: {status}")
    return {"runs": list_approval_runs(status=status, limit=limit)}


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
    run = get_approval_run_detail(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    return run


@app.post("/runs/{run_id}/override")
def override_held_invoice(run_id: str, payload: dict) -> dict:
    """Send a held invoice back to the approval queue with an audited reason.

    This does not post anything. The run still needs an explicit approval.
    """
    reason = str(payload.get("reason", "")).strip()
    if len(reason) < 5:
        raise HTTPException(
            status_code=400,
            detail="Give a reason of at least 5 characters for overriding the hold.",
        )
    approval_run = get_approval_run(run_id)
    if approval_run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    if approval_run["status"] != "held":
        raise HTTPException(
            status_code=409,
            detail=f"Only held runs can be overridden; run is {approval_run['status']}",
        )

    # Start the approval thread first. If the status update then fails, the
    # run stays held and the paused thread is harmless.
    app.state.invoice_graph.invoke(
        {"run_id": run_id, "candidate": approval_run["candidate"]},
        {"configurable": {"thread_id": run_id}},
    )
    try:
        # The reason is stored permanently in the audit trail, so strip PII first.
        override_held_approval_run(run_id, redact_text(reason))
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return {
        "run_id": run_id,
        "status": "needs_approval",
        "candidate": approval_run["candidate"],
        "next_action": f"/runs/{run_id}/approve",
    }


@app.get("/invoices")
def list_invoices(limit: int = Query(default=200, ge=1, le=500)) -> dict:
    return {"invoices": list_posted_invoices(limit=limit)}


@app.get("/payments")
def list_recorded_payments(limit: int = Query(default=200, ge=1, le=500)) -> dict:
    return {"payments": list_payments(limit=limit)}


@app.get("/reports/summary")
def get_vendor_report(
    period: str = Query(default="monthly"),
    as_of: str | None = Query(default=None),
) -> dict:
    """Deterministic owner report: purchases, payments, GST, and ageing."""
    try:
        key = normalize_period(period)
        day = date.fromisoformat(as_of) if as_of else None
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="period must be weekly, monthly, or yearly; as_of must be YYYY-MM-DD",
        ) from error
    try:
        return generate_vendor_report(key, day)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.get("/audit-events")
def list_audit_trail(limit: int = Query(default=300, ge=1, le=1000)) -> dict:
    return {"events": list_audit_events(limit=limit)}


@app.get("/audit-events/verify")
def verify_audit_trail() -> dict:
    return verify_audit_chain()


@app.get("/privacy/status")
def privacy_status() -> dict:
    try:
        chain = verify_audit_chain(limit=5000)
    except Exception as error:  # noqa: BLE001 - status must remain readable
        chain = {"valid": False, "error": type(error).__name__}
    return {
        "mode": settings.privacy_mode,
        "encryption_enabled": settings.privacy_encryption_enabled,
        "key_version": settings.privacy_key_version,
        "media_retention_days": settings.privacy_media_retention_days,
        "message_retention_days": settings.privacy_message_retention_days,
        "audit_retention_days": settings.privacy_audit_retention_days,
        "dlp_enabled": settings.privacy_dlp_enabled,
        "audit_chain": chain,
    }


# --- TallyPrime Export ------------------------------------------------------
# Exports exist only for invoices a person approved; see tally/eligibility.py.


def _export_format(value: str) -> str:
    export_format = (value or "xml").lower()
    if export_format not in TALLY_FORMATS:
        raise HTTPException(status_code=400, detail="format must be 'xml' or 'json'")
    return export_format


def _export_date(value) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as error:
        raise HTTPException(
            status_code=400, detail="since/until must be YYYY-MM-DD"
        ) from error


@app.get("/tally/settings")
def get_tally_mapping() -> dict:
    return {
        "settings": get_tally_settings(),
        "defaults": TALLY_DEFAULTS,
        "suppliers": list_tally_supplier_ledgers(),
        "stock_items": list_tally_stock_items(),
    }


@app.put("/tally/settings")
def update_tally_mapping(payload: dict) -> dict:
    gstin = str(payload.get("company_gstin") or "").strip().upper()
    if gstin and not GSTIN_PATTERN.fullmatch(gstin):
        raise HTTPException(status_code=400, detail="Company GSTIN is not a valid 15-character GSTIN.")
    payload = {**payload, "company_gstin": gstin or None}
    for field_name in ("cgst_ledger", "sgst_ledger", "igst_ledger"):
        if payload.get(field_name) is not None and not str(payload.get(field_name)).strip():
            payload[field_name] = None
    return {"settings": save_tally_settings(payload), "defaults": TALLY_DEFAULTS}


@app.put("/tally/suppliers")
def update_tally_supplier(payload: dict) -> dict:
    supplier_name = str(payload.get("supplier_name") or "").strip()
    supplier_ledger = str(payload.get("supplier_ledger") or "").strip()
    if not supplier_name or not supplier_ledger:
        raise HTTPException(status_code=400, detail="supplier_name and supplier_ledger are required.")
    purchase_ledger = str(payload.get("purchase_ledger") or "").strip() or None
    save_tally_supplier_ledger(tally_supplier_key(supplier_name), supplier_name, supplier_ledger, purchase_ledger)
    return {"suppliers": list_tally_supplier_ledgers()}


@app.get("/tally/stock-items")
def list_tally_stock_item_mappings() -> dict:
    return {"stock_items": list_tally_stock_items()}


@app.put("/tally/stock-items")
def update_tally_stock_item(payload: dict) -> dict:
    description = str(payload.get("item_description") or "").strip()
    stock_item_name = str(payload.get("stock_item_name") or "").strip()
    if not description or not stock_item_name:
        raise HTTPException(
            status_code=400,
            detail="item_description and stock_item_name are required.",
        )
    supplier_name = str(payload.get("supplier_name") or "").strip()
    supplier = tally_supplier_key(supplier_name) if supplier_name else ""
    unit = str(payload.get("unit") or "Nos").strip() or "Nos"
    godown = str(payload.get("godown") or "Main Location").strip() or "Main Location"
    hsn_code = str(payload.get("hsn_code") or "").strip() or None
    stock_item = save_tally_stock_item(
        supplier,
        stock_item_key(description),
        stock_item_name,
        unit,
        godown,
        hsn_code,
        description,
    )
    return {"stock_item": stock_item, "stock_items": list_tally_stock_items()}


@app.get("/runs/{run_id}/tally-export")
def preview_tally_export(run_id: str, export_format: str = Query(default="xml", alias="format")) -> dict:
    """Check eligibility and preview the voucher. Stores nothing."""
    try:
        return preview_tally(run_id, _export_format(export_format)) | {"exports": list_tally_exports(run_id)}
    except TallyExportNotFound as error:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}") from error


@app.post("/runs/{run_id}/tally-export")
def create_tally_export_file(run_id: str, payload: dict | None = None) -> dict:
    """Export approved invoice to TallyPrime: validate, generate, and store the file."""
    payload = payload or {}
    export_format = _export_format(payload.get("format", "xml"))
    try:
        return create_tally(run_id, export_format, force=bool(payload.get("force")))
    except TallyExportNotFound as error:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}") from error
    except TallyExportAlreadyExists as error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "This invoice was already exported to TallyPrime. "
                    "Re-export only if the previous import failed."
                ),
                "exports": error.exports,
            },
        ) from error
    except TallyExportBlocked as error:
        raise HTTPException(
            status_code=409,
            detail={"message": "This invoice cannot be exported to TallyPrime yet.", **error.eligibility.as_dict()},
        ) from error


@app.get("/payments/{payment_id}/tally-export")
def preview_payment_tally_export(
    payment_id: int, export_format: str = Query(default="xml", alias="format")
) -> dict:
    """Check whether a matched payment can become a Payment voucher."""
    try:
        return preview_tally_payment(payment_id, _export_format(export_format))
    except TallyPaymentNotFound as error:
        raise HTTPException(status_code=404, detail=f"Unknown payment: {payment_id}") from error


@app.post("/payments/{payment_id}/tally-export")
def create_payment_tally_export(payment_id: int, payload: dict | None = None) -> dict:
    payload = payload or {}
    export_format = _export_format(payload.get("format", "xml"))
    try:
        return export_tally_payment(
            payment_id, export_format, force=bool(payload.get("force"))
        )
    except TallyPaymentNotFound as error:
        raise HTTPException(status_code=404, detail=f"Unknown payment: {payment_id}") from error
    except TallyExportAlreadyExists as error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "This payment was already exported to TallyPrime. "
                    "Re-export only if the previous import failed."
                ),
                "exports": error.exports,
            },
        ) from error
    except TallyExportBlocked as error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "This payment cannot be exported to TallyPrime yet.",
                **error.eligibility.as_dict(),
            },
        ) from error


@app.get("/runs/{run_id}/tally-debit-note")
def preview_debit_note_route(
    run_id: str, export_format: str = Query(default="xml", alias="format")
) -> dict:
    """Preview the reversal of an approved invoice as a Debit Note."""
    try:
        return preview_tally_debit_note(run_id, _export_format(export_format))
    except TallyExportNotFound as error:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}") from error


@app.post("/runs/{run_id}/tally-debit-note")
def create_tally_debit_note_file(run_id: str, payload: dict | None = None) -> dict:
    payload = payload or {}
    export_format = _export_format(payload.get("format", "xml"))
    try:
        return create_tally_debit_note(
            run_id,
            str(payload.get("reason") or "").strip(),
            export_format,
            force=bool(payload.get("force")),
        )
    except TallyExportNotFound as error:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}") from error
    except TallyExportAlreadyExists as error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "A debit note was already exported for this invoice. "
                    "Pass force to create another one."
                ),
                "exports": error.exports,
            },
        ) from error
    except TallyExportBlocked as error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "This invoice cannot become a debit note yet.",
                **error.eligibility.as_dict(),
            },
        ) from error
    except TallyDebitNoteBlocked as error:
        raise HTTPException(
            status_code=409,
            detail={"message": "This invoice cannot become a debit note yet.", "blockers": error.blockers},
        ) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.get("/runs/{run_id}/tally-masters")
def download_tally_masters(run_id: str) -> Response:
    """Companion file that creates the ledgers/stock items the voucher needs."""
    try:
        document = build_tally_masters(run_id)
    except TallyExportNotFound as error:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}") from error
    except TallyMastersUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return Response(
        content=document.content.encode("utf-8"),
        media_type=f"{document.mime_type}; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{document.file_name}"',
            "X-Content-SHA256": document.sha256,
        },
    )


@app.get("/tally-exports")
def list_all_tally_exports(limit: int = Query(default=100, ge=1, le=500)) -> dict:
    return {"exports": list_tally_exports(limit=limit)}


@app.post("/tally-exports/batch")
def create_tally_batch_export_file(payload: dict | None = None) -> dict:
    """One TallyPrime import file for many approved vouchers."""
    payload = payload or {}
    export_format = _export_format(payload.get("format", "xml"))
    run_ids = payload.get("run_ids")
    if run_ids is not None and (
        not isinstance(run_ids, list)
        or not all(isinstance(item, str) for item in run_ids)
    ):
        raise HTTPException(status_code=400, detail="run_ids must be a list of run IDs.")
    try:
        limit = int(payload.get("limit") or 100)
    except (TypeError, ValueError) as error:
        raise HTTPException(status_code=400, detail="limit must be a number.") from error
    if not 1 <= limit <= 200:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 200.")
    try:
        return create_tally_batch(
            run_ids=run_ids or None,
            since=_export_date(payload.get("since")),
            until=_export_date(payload.get("until")),
            export_format=export_format,
            limit=limit,
            force=bool(payload.get("force")),
        )
    except TallyBatchExportEmpty as error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "No eligible invoices in this batch.",
                "skipped": error.skipped,
            },
        ) from error


@app.get("/tally-exports/batch")
def list_tally_batches(limit: int = Query(default=100, ge=1, le=500)) -> dict:
    return {"batch_exports": list_tally_batch_exports(limit=limit)}


@app.get("/tally-exports/batch/{batch_id}/download")
def download_tally_batch_export(batch_id: int) -> Response:
    record = get_tally_batch_export(batch_id, include_content=True)
    if record is None:
        raise HTTPException(status_code=404, detail="Unknown batch export")
    if record.get("content_hmac") and not verify_hmac(
        record["content"], record["content_hmac"], "export-hmac"
    ):
        raise HTTPException(
            status_code=409,
            detail="Export signature mismatch; regenerate the batch file.",
        )
    return Response(
        content=record["content"].encode("utf-8"),
        media_type=f"{record['mime_type']}; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{record["file_name"]}"',
            "X-Content-SHA256": record["sha256"],
        },
    )


@app.get("/tally-exports/{export_id}")
def get_tally_export_details(export_id: int) -> dict:
    record = get_tally_export(export_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Unknown export")
    return record


@app.get("/tally-exports/{export_id}/download")
def download_tally_export(export_id: int) -> Response:
    record = get_tally_export(export_id, include_content=True)
    if record is None:
        raise HTTPException(status_code=404, detail="Unknown export")
    if record.get("content_hmac") and not verify_hmac(
        record["content"], record["content_hmac"], "export-hmac"
    ):
        raise HTTPException(
            status_code=409,
            detail="Export signature mismatch; regenerate the file.",
        )
    return Response(
        content=record["content"].encode("utf-8"),
        media_type=f"{record['mime_type']}; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{record["file_name"]}"',
            "X-Content-SHA256": record["sha256"],
        },
    )
