"""Business onboarding state machine shared by WhatsApp and the simulator.

Flow: START → language → business name → GSTIN → bookkeeping choice
→ Tally chat setup / Zoho chat setup / finished (None).
"""

import re
from decimal import Decimal, InvalidOperation
from typing import Any

import psycopg

from infer.chat_text import say
from infer.config import get_settings
from infer.database import (
    complete_business_profile,
    delete_tally_setup_session,
    delete_whatsapp_onboarding,
    get_business_profile,
    get_whatsapp_onboarding,
    register_party_from_chat,
    save_business_profile,
    save_chat_session,
    save_whatsapp_contact,
    save_whatsapp_onboarding,
)
from infer.language import language_menu, parse_language_option
from infer.rules.gst_rules import GSTIN_PATTERN
from infer.tally.gst import state_name
from infer.tally.setup_service import begin_tally_setup, handle_tally_setup_text
from infer.zoho.errors import ZohoError
from infer.zoho.service import (
    get_zoho_masters,
    get_zoho_status,
    save_zoho_mapping,
    start_zoho_oauth,
)

START_COMMANDS = {"start", "reset", "restart", "change business"}
GREETINGS = {"start", "hi", "hello", "hey", "namaste"}

_SKIP = {
    "skip",
    "accept",
    "yes",
    "ok",
    "okay",
    "theek",
    "thik",
    "haan",
    "ha",
    "chhodo",
    "छोड़ें",
    "हाँ",
    "हां",
}
_CANCEL = {
    "cancel",
    "stop",
    "quit",
    "exit",
    "back",
    "band karo",
    "radd",
    "radd karo",
    "रद्द",
    "रद्द करें",
    "बंद करो",
}
_SAVE = {
    "save",
    "yes",
    "confirm",
    "done",
    "ok",
    "okay",
    "y",
    "haan",
    "haa",
    "ha",
    "theek hai",
    "thik hai",
    "save karo",
    "हाँ",
    "हां",
    "सेव",
    "सेव करें",
    "सेव करो",
    "ठीक है",
}
_RESEND = {"resend", "link", "again", "new link", "dobara", "phir se", "दोबारा"}
_NONE_CHOICE = {
    "3",
    "none",
    "no",
    "nope",
    "nothing",
    "skip",
    "nahi",
    "nahin",
    "na",
    "koi nahi",
    "नहीं",
    "नही",
    "कुछ नहीं",
}
_TALLY_CHOICE = {"1", "tally", "tallyprime", "tally prime", "tallyp"}
_ZOHO_CHOICE = {"2", "zoho", "zoho books", "zohobooks", "zoho book"}
TAX_RATES = ("5", "12", "18", "28")


def _clean(text: str) -> str:
    return " ".join((text or "").strip().casefold().split())


def _command(text: str) -> str:
    return _clean(text).strip(" .!।,")


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _is_admin_number(sender_id: str) -> bool:
    admins = {
        _digits(number)
        for number in (get_settings().whatsapp_admin_numbers or "").split(",")
    }
    admins.discard("")
    return _digits(sender_id) in admins


def _owner_allowed(sender_id: str, channel: str, profile: dict | None) -> bool:
    if channel == "simulator" or profile is None:
        return True
    owner_phone = str(profile.get("owner_phone") or "")
    if owner_phone == sender_id:
        return True
    owner_digits = _digits(owner_phone)
    sender_digits = _digits(sender_id)
    if owner_digits and sender_digits and owner_digits == sender_digits:
        return True
    return _is_admin_number(sender_id)


def _actor(sender_id: str, channel: str) -> str:
    if channel == "simulator":
        return "chat_operator"
    return f"whatsapp:{_digits(sender_id)}"


def _result(reply: str, reply_language: str, stage: str, **data: Any) -> dict:
    return {
        "reply": reply,
        "language": reply_language,
        "intent": "onboarding",
        "data": {
            "stage": stage,
            **data,
        },
    }


def _persist(
    sender_id: str,
    state: str,
    session: dict,
    *,
    metadata: dict | None = None,
    language: str | None = None,
    bookkeeping_software: str | None = None,
) -> None:
    save_whatsapp_onboarding(
        sender_id,
        state,
        party_name=session.get("party_name"),
        gstin=session.get("gstin"),
        language=language if language is not None else session.get("language"),
        bookkeeping_software=(
            bookkeeping_software
            if bookkeeping_software is not None
            else session.get("bookkeeping_software")
        ),
        metadata=metadata if metadata is not None else session.get("metadata") or {},
    )


def _load_session(sender_id: str) -> dict | None:
    session = get_whatsapp_onboarding(sender_id)
    if session is None:
        return None
    session = dict(session)
    session["metadata"] = session.get("metadata") or {}
    return session


def _begin_restart(
    sender_id: str, conversation_id: str, language: str
) -> dict:
    delete_whatsapp_onboarding(sender_id)
    try:
        delete_tally_setup_session(conversation_id)
    except psycopg.Error:
        pass
    save_whatsapp_onboarding(sender_id, "awaiting_language", metadata={})
    return _result(language_menu(), language, "awaiting_language")


def _initial_onboarding(
    sender_id: str,
    conversation_id: str,
    text: str,
    normalized: str,
    language: str,
    channel: str,
) -> dict:
    if normalized.startswith("join "):
        save_whatsapp_onboarding(sender_id, "awaiting_start", metadata={})
        return _result(
            say(language, "sandbox_connected"),
            language,
            "awaiting_start",
        )
    if normalized in GREETINGS or normalized in START_COMMANDS:
        return _begin_restart(sender_id, conversation_id, language)
    save_whatsapp_onboarding(sender_id, "awaiting_start", metadata={})
    return _result(say(language, "welcome_start"), language, "awaiting_start")


def _parse_bookkeeping(text: str) -> str | None:
    command = _command(text)
    if command in _TALLY_CHOICE or command.startswith("tally"):
        return "tally"
    if command in _ZOHO_CHOICE or command.startswith("zoho"):
        return "zoho"
    if command in _NONE_CHOICE:
        return "none"
    if any(word in command for word in ("tally", "टैली", "टेली")):
        return "tally"
    if "zoho" in command or "ज़ोहो" in command or "जोहो" in command:
        return "zoho"
    return None


def _choose(text: str, options: list[dict], key: str) -> dict | None:
    command = _command(text)
    if not command:
        return None
    if command.isdigit():
        index = int(command)
        if 1 <= index <= len(options):
            return options[index - 1]
        return None
    exact = [
        option
        for option in options
        if str(option.get(key) or "").casefold() == command
    ]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        return None
    matches = [
        option
        for option in options
        if command in str(option.get(key) or "").casefold()
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def _numbered(options: list[dict], key: str) -> str:
    return "\n".join(
        f"{index}. {option.get(key)}"
        for index, option in enumerate(options, start=1)
    )


def _complete_onboarding(
    sender_id: str,
    conversation_id: str,
    session: dict,
    bookkeeping: str,
    reply: str,
    language: str,
    channel: str,
) -> dict:
    name = session.get("party_name") or "Business"
    gstin = session.get("gstin") or ""
    complete_business_profile(bookkeeping)
    if channel == "whatsapp":
        save_whatsapp_contact(
            sender_id,
            name,
            gstin,
            language=language,
        )
    register_party_from_chat(name, gstin, language)
    save_chat_session(
        conversation_id,
        {
            "active_supplier_name": name,
            "active_supplier_gstin": gstin,
            "language": language,
        },
    )
    delete_whatsapp_onboarding(sender_id)
    return _result(
        reply,
        language,
        "complete",
        completed=True,
        party_name=name,
        gstin=gstin,
        bookkeeping_software=bookkeeping,
    )


def _start_zoho_oauth(
    sender_id: str,
    conversation_id: str,
    session: dict,
    language: str,
) -> dict:
    metadata = {"zoho": {}}
    try:
        body = start_zoho_oauth(flow="onboarding", conversation_id=conversation_id)
    except ZohoError:
        _persist(
            sender_id,
            "awaiting_bookkeeping",
            session,
            metadata={},
            language=language,
        )
        return _result(
            say(language, "zoho_unavailable"),
            language,
            "awaiting_bookkeeping",
            bookkeeping_software=session.get("bookkeeping_software"),
        )
    session["bookkeeping_software"] = "zoho"
    _persist(
        sender_id,
        "bookkeeping_zoho_oauth",
        session,
        metadata=metadata,
        language=language,
    )
    return _result(
        say(language, "zoho_connect_instructions", url=body["authorize_url"]),
        language,
        "bookkeeping_zoho_oauth",
    )


def _zoho_review_text(session: dict, language: str, zoho: dict) -> str:
    not_set = say(language, "zoho_not_set")

    def account_name(key: str) -> str:
        item = zoho.get(key)
        return item.get("account_name") if isinstance(item, dict) else not_set

    tax_map = zoho.get("tax_map") or {}
    taxes = (
        ", ".join(
            f"{rate}% → {entry.get('name') or entry.get('tax_id')}"
            for rate, entry in sorted(
                tax_map.items(), key=lambda item: float(item[0])
            )
            if isinstance(entry, dict)
        )
        or not_set
    )
    unmapped = [rate for rate in TAX_RATES if rate not in tax_map]
    return say(
        language,
        "zoho_setup_review",
        org=zoho.get("organization_name") or not_set,
        gstin=session.get("gstin") or not_set,
        purchase=account_name("purchase_account"),
        freight=account_name("freight_account"),
        other=account_name("other_charges_account"),
        cess=account_name("cess_account"),
        taxes=taxes,
        unmapped=", ".join(f"{rate}%" for rate in unmapped) or "—",
    )


def _tax_candidates(taxes: list[dict], rate: str) -> list[dict]:
    try:
        target = Decimal(rate)
    except InvalidOperation:
        return []
    matches: list[dict] = []
    for tax in taxes:
        raw = tax.get("tax_percentage")
        if raw in (None, ""):
            continue
        try:
            percentage = Decimal(str(raw))
        except InvalidOperation:
            continue
        if percentage == target:
            matches.append(tax)
    gst = [
        tax
        for tax in matches
        if "gst" in str(tax.get("tax_name") or "").casefold()
    ]
    groups = [
        tax
        for tax in gst
        if str(tax.get("tax_type") or "").casefold() in {"tax_group", "group"}
    ]
    chosen = groups or gst or matches
    return sorted(
        chosen,
        key=lambda tax: str(tax.get("tax_name") or "").casefold(),
    )


def _unique_component_account(
    accounts: list[dict], *needles: str
) -> dict | None:
    matches = [
        account
        for account in accounts
        if any(
            needle in str(account.get("account_name") or "").casefold()
            for needle in needles
        )
    ]
    return matches[0] if len(matches) == 1 else None


def _purchase_candidates(accounts: list[dict]) -> tuple[list[dict], dict | None]:
    purchase = [
        account
        for account in accounts
        if "purchase" in str(account.get("account_name") or "").casefold()
    ]
    expenses = [
        account
        for account in accounts
        if any(
            marker in str(account.get("account_type") or "").casefold()
            for marker in ("expense", "cost")
        )
    ]
    shortlist = (purchase or expenses or accounts)[:10]
    suggestion = (
        purchase[0]
        if len(purchase) == 1
        else (shortlist[0] if len(shortlist) == 1 else None)
    )
    return shortlist, suggestion


def _zoho_purchase_prompt(
    sender_id: str,
    session: dict,
    language: str,
    text: str | None,
    masters: dict,
) -> dict:
    zoho = session["metadata"].setdefault("zoho", {})
    accounts = [
        account
        for account in masters.get("accounts") or []
        if account.get("is_active", True)
    ]
    shortlist, suggestion = _purchase_candidates(accounts)

    if text is not None:
        command = _command(text)
        if command in _CANCEL:
            session["metadata"] = {}
            _persist(
                sender_id,
                "awaiting_bookkeeping",
                session,
                metadata={},
                language=language,
            )
            return _result(
                say(language, "zoho_setup_cancelled"),
                language,
                "awaiting_bookkeeping",
                bookkeeping_software=session.get("bookkeeping_software"),
            )
        if command in _SKIP or command in _SAVE:
            if suggestion is None:
                reply = (
                    say(language, "zoho_account_required")
                    + "\n\n"
                    + _purchase_prompt_text(
                        language, shortlist, suggestion
                    )
                )
                _persist(sender_id, "bookkeeping_zoho_purchase", session, language=language)
                return _result(
                    reply, language, "bookkeeping_zoho_purchase"
                )
            chosen = suggestion
        elif command.isdigit():
            index = int(command)
            chosen = shortlist[index - 1] if 1 <= index <= len(shortlist) else None
        else:
            chosen = _choose(text, accounts, "account_name")
        if chosen is None:
            reply = (
                say(language, "zoho_invalid_account")
                + "\n\n"
                + _purchase_prompt_text(language, shortlist, suggestion)
            )
            _persist(sender_id, "bookkeeping_zoho_purchase", session, language=language)
            return _result(reply, language, "bookkeeping_zoho_purchase")
        zoho["purchase_account"] = {
            "account_id": chosen["account_id"],
            "account_name": chosen["account_name"],
        }
        for key, needles in (
            ("freight_account", ("freight",)),
            ("other_charges_account", ("other charge", "other charges")),
            ("cess_account", ("cess",)),
        ):
            match = _unique_component_account(accounts, *needles)
            zoho[key] = (
                {
                    "account_id": match["account_id"],
                    "account_name": match["account_name"],
                }
                if match
                else None
            )
        session["metadata"]["zoho"] = zoho
        _persist(
            sender_id,
            "bookkeeping_zoho_tax",
            session,
            metadata=session["metadata"],
            language=language,
        )
        return _zoho_tax_flow(
            sender_id, session, language, None, masters
        )

    _persist(sender_id, "bookkeeping_zoho_purchase", session, language=language)
    return _result(
        _purchase_prompt_text(language, shortlist, suggestion),
        language,
        "bookkeeping_zoho_purchase",
    )


def _purchase_prompt_text(
    language: str, shortlist: list[dict], suggestion: dict | None
) -> str:
    suggestion_text = (
        say(
            language,
            "zoho_purchase_suggestion",
            name=suggestion["account_name"],
        )
        if suggestion
        else ""
    )
    options = ""
    if shortlist:
        options = "\n" + _numbered(shortlist, "account_name")
    return say(
        language,
        "zoho_choose_purchase",
        suggestion=suggestion_text,
        options=options,
    )


def _zoho_tax_flow(
    sender_id: str,
    session: dict,
    language: str,
    text: str | None,
    masters: dict,
) -> dict:
    zoho = session["metadata"].setdefault("zoho", {})
    taxes = masters.get("taxes") or []
    tax_map: dict = zoho.setdefault("tax_map", {})
    skipped: list[str] = zoho.setdefault("skipped_tax_rates", [])
    pending_rate = zoho.get("pending_rate")

    if text is not None and pending_rate:
        command = _command(text)
        if command in _CANCEL:
            session["metadata"] = {}
            _persist(sender_id, "awaiting_bookkeeping", session, metadata={}, language=language)
            return _result(
                say(language, "zoho_setup_cancelled"),
                language,
                "awaiting_bookkeeping",
                bookkeeping_software=session.get("bookkeeping_software"),
            )
        candidates = _tax_candidates(taxes, pending_rate)
        if command in _SKIP:
            if pending_rate not in skipped:
                skipped.append(pending_rate)
            chosen = None
        else:
            chosen = _choose(text, candidates, "tax_name")
            if chosen is None and command.isdigit():
                index = int(command)
                chosen = candidates[index - 1] if 1 <= index <= len(candidates) else None
        if chosen is None and command not in _SKIP:
            reply = (
                say(language, "zoho_invalid_tax")
                + "\n\n"
                + say(
                    language,
                    "zoho_choose_tax",
                    rate=pending_rate,
                    options="\n" + _numbered(candidates, "tax_name"),
                )
            )
            _persist(sender_id, "bookkeeping_zoho_tax", session, language=language)
            return _result(reply, language, "bookkeeping_zoho_tax")
        if chosen is not None:
            tax_map[pending_rate] = {
                "tax_id": chosen["tax_id"],
                "name": chosen.get("tax_name"),
            }
        zoho["pending_rate"] = None
        session["metadata"]["zoho"] = zoho
        _persist(
            sender_id,
            "bookkeeping_zoho_tax",
            session,
            metadata=session["metadata"],
            language=language,
        )

    for rate in TAX_RATES:
        if rate in tax_map or rate in skipped or rate == zoho.get("pending_rate"):
            continue
        candidates = _tax_candidates(taxes, rate)
        if len(candidates) == 1:
            tax_map[rate] = {
                "tax_id": candidates[0]["tax_id"],
                "name": candidates[0].get("tax_name"),
            }
        elif len(candidates) > 1:
            zoho["pending_rate"] = rate
            break
        else:
            skipped.append(rate)

    pending_rate = zoho.get("pending_rate")
    session["metadata"]["zoho"] = zoho
    if pending_rate:
        candidates = _tax_candidates(taxes, pending_rate)
        _persist(
            sender_id,
            "bookkeeping_zoho_tax",
            session,
            metadata=session["metadata"],
            language=language,
        )
        reply = say(
            language,
            "zoho_choose_tax",
            rate=pending_rate,
            options="\n" + _numbered(candidates, "tax_name"),
        )
        return _result(reply, language, "bookkeeping_zoho_tax")

    _persist(
        sender_id,
        "bookkeeping_zoho_review",
        session,
        metadata=session["metadata"],
        language=language,
    )
    return _result(
        _zoho_review_text(session, language, zoho),
        language,
        "bookkeeping_zoho_review",
    )


def _zoho_start_mapping_steps(
    sender_id: str,
    session: dict,
    language: str,
    status: dict,
) -> dict:
    organizations = status.get("organizations") or []
    if len(organizations) == 1:
        org = organizations[0]
        try:
            save_zoho_mapping(
                {"organization_id": org["organization_id"]},
                "chat_operator",
            )
        except ZohoError as caught:
            _persist(
                sender_id,
                "bookkeeping_zoho_oauth",
                session,
                language=language,
            )
            return _result(
                say(language, "zoho_setup_failed", detail=str(caught)),
                language,
                "bookkeeping_zoho_oauth",
            )
        session["metadata"]["zoho"] = {
            "organization_id": org["organization_id"],
            "organization_name": org.get("organization_name") or "",
        }
        return _zoho_load_and_purchase(sender_id, session, language)

    session["metadata"]["zoho"] = {}
    _persist(
        sender_id,
        "bookkeeping_zoho_org",
        session,
        metadata=session["metadata"],
        language=language,
    )
    reply = say(
        language,
        "zoho_choose_org",
        options="\n" + _numbered(organizations, "organization_name"),
    )
    return _result(reply, language, "bookkeeping_zoho_org")


def _zoho_load_and_purchase(
    sender_id: str, session: dict, language: str
) -> dict:
    try:
        masters = get_zoho_masters()
    except ZohoError as caught:
        _persist(
            sender_id,
            "bookkeeping_zoho_purchase",
            session,
            metadata=session["metadata"],
            language=language,
        )
        return _result(
            say(language, "zoho_masters_failed", detail=str(caught)),
            language,
            "bookkeeping_zoho_purchase",
        )
    return _zoho_purchase_prompt(
        sender_id, session, language, None, masters
    )


def _handle_zoho_state(
    sender_id: str,
    conversation_id: str,
    session: dict,
    state: str,
    text: str,
    language: str,
    channel: str,
) -> dict:
    if state == "bookkeeping_zoho_oauth":
        command = _command(text)
        if command in _CANCEL:
            session["metadata"] = {}
            _persist(sender_id, "awaiting_bookkeeping", session, metadata={}, language=language)
            return _result(say(language, "zoho_setup_cancelled"), language, "awaiting_bookkeeping")
        if command in _RESEND:
            return _start_zoho_oauth(sender_id, conversation_id, session, language)
        status = get_zoho_status()
        if not status.get("connected") or status.get("connection_status") == "needs_reauth":
            _persist(sender_id, "bookkeeping_zoho_oauth", session, language=language)
            return _result(say(language, "zoho_waiting"), language, "bookkeeping_zoho_oauth")
        if not status.get("organizations"):
            _persist(sender_id, "bookkeeping_zoho_oauth", session, language=language)
            return _result(say(language, "zoho_no_organizations"), language, "bookkeeping_zoho_oauth")
        return _zoho_start_mapping_steps(sender_id, session, language, status)

    if state == "bookkeeping_zoho_org":
        command = _command(text)
        if command in _CANCEL:
            session["metadata"] = {}
            _persist(sender_id, "awaiting_bookkeeping", session, metadata={}, language=language)
            return _result(say(language, "zoho_setup_cancelled"), language, "awaiting_bookkeeping")
        status = get_zoho_status()
        if not status.get("connected") or status.get("connection_status") == "needs_reauth":
            _persist(sender_id, "bookkeeping_zoho_oauth", session, language=language)
            return _result(say(language, "zoho_waiting"), language, "bookkeeping_zoho_oauth")
        organizations = status.get("organizations") or []
        org = _choose(text, organizations, "organization_name")
        if org is None:
            reply = (
                say(language, "zoho_invalid_org")
                + "\n\n"
                + say(
                    language,
                    "zoho_choose_org",
                    options="\n" + _numbered(organizations, "organization_name"),
                )
            )
            _persist(sender_id, "bookkeeping_zoho_org", session, language=language)
            return _result(reply, language, "bookkeeping_zoho_org")
        try:
            save_zoho_mapping(
                {"organization_id": org["organization_id"]}, "chat_operator"
            )
        except ZohoError as caught:
            _persist(sender_id, "bookkeeping_zoho_org", session, language=language)
            return _result(
                say(language, "zoho_setup_failed", detail=str(caught)),
                language,
                "bookkeeping_zoho_org",
            )
        session["metadata"]["zoho"] = {
            "organization_id": org["organization_id"],
            "organization_name": org.get("organization_name") or "",
        }
        return _zoho_load_and_purchase(sender_id, session, language)

    if state == "bookkeeping_zoho_purchase":
        try:
            masters = get_zoho_masters()
        except ZohoError as caught:
            _persist(sender_id, "bookkeeping_zoho_purchase", session, language=language)
            return _result(
                say(language, "zoho_masters_failed", detail=str(caught)),
                language,
                "bookkeeping_zoho_purchase",
            )
        return _zoho_purchase_prompt(sender_id, session, language, text, masters)

    if state == "bookkeeping_zoho_tax":
        try:
            masters = get_zoho_masters()
        except ZohoError as caught:
            _persist(sender_id, "bookkeeping_zoho_tax", session, language=language)
            return _result(
                say(language, "zoho_masters_failed", detail=str(caught)),
                language,
                "bookkeeping_zoho_tax",
            )
        return _zoho_tax_flow(sender_id, session, language, text, masters)

    # bookkeeping_zoho_review
    command = _command(text)
    zoho = session["metadata"].setdefault("zoho", {})
    if command in _CANCEL:
        session["metadata"] = {}
        _persist(sender_id, "awaiting_bookkeeping", session, metadata={}, language=language)
        return _result(say(language, "zoho_setup_cancelled"), language, "awaiting_bookkeeping")
    if command in {"1", "purchase", "account"}:
        session["metadata"]["zoho"] = {
            key: value
            for key, value in zoho.items()
            if key
            in {
                "organization_id",
                "organization_name",
                "tax_map",
                "skipped_tax_rates",
            }
        }
        return _zoho_load_and_purchase(sender_id, session, language)
    if command in {"2", "tax", "taxes", "gst"}:
        zoho.pop("tax_map", None)
        zoho.pop("skipped_tax_rates", None)
        zoho.pop("pending_rate", None)
        session["metadata"]["zoho"] = zoho
        try:
            masters = get_zoho_masters()
        except ZohoError as caught:
            _persist(sender_id, "bookkeeping_zoho_review", session, language=language)
            return _result(
                say(language, "zoho_masters_failed", detail=str(caught)),
                language,
                "bookkeeping_zoho_review",
            )
        return _zoho_tax_flow(sender_id, session, language, None, masters)
    if command in _SAVE:
        purchase = zoho.get("purchase_account")
        if not purchase:
            _persist(sender_id, "bookkeeping_zoho_review", session, language=language)
            return _result(
                say(language, "zoho_account_required")
                + "\n\n"
                + _zoho_review_text(session, language, zoho),
                language,
                "bookkeeping_zoho_review",
            )
        org_id = zoho.get("organization_id")
        payload = {
            "organization_id": org_id,
            "purchase_account_id": purchase["account_id"],
            "purchase_account_name": purchase["account_name"],
            "freight_account_id": (
                (zoho.get("freight_account") or {}).get("account_id")
            ),
            "other_charges_account_id": (
                (zoho.get("other_charges_account") or {}).get("account_id")
            ),
            "cess_account_id": (zoho.get("cess_account") or {}).get("account_id"),
            "tax_map": zoho.get("tax_map") or {},
            "company_gstin": session.get("gstin"),
        }
        try:
            saved = save_zoho_mapping(payload, _actor(sender_id, channel))
        except ZohoError as caught:
            _persist(sender_id, "bookkeeping_zoho_review", session, language=language)
            return _result(
                say(language, "zoho_setup_failed", detail=str(caught)),
                language,
                "bookkeeping_zoho_review",
            )
        organization = (
            zoho.get("organization_name")
            or (saved.get("status") or {}).get("organization_name")
            or "Zoho Books"
        )
        reply = say(
            language,
            "onboarding_complete_zoho",
            name=session.get("party_name") or "there",
            organization=organization,
        )
        return _complete_onboarding(
            sender_id,
            conversation_id,
            session,
            "zoho",
            reply,
            language,
            channel,
        )

    _persist(sender_id, "bookkeeping_zoho_review", session, language=language)
    return _result(
        _zoho_review_text(session, language, zoho),
        language,
        "bookkeeping_zoho_review",
    )


def handle_onboarding_message(
    sender_id: str,
    conversation_id: str,
    text: str,
    language: str = "english",
    *,
    channel: str = "whatsapp",
) -> dict | None:
    """Advance onboarding for a sender, or return None when not onboarding."""
    normalized = _clean(text)
    session = _load_session(sender_id)
    restart = normalized in START_COMMANDS
    profile = get_business_profile()

    if (
        profile is not None
        and not _owner_allowed(sender_id, channel, profile)
        and (session is not None or restart or channel == "whatsapp")
    ):
        return _result(
            say(language, "onboarding_owner_only"),
            language,
            "owner_only",
        )

    if session is None:
        if channel == "simulator" and not restart:
            return None
        return _initial_onboarding(
            sender_id,
            conversation_id,
            text,
            normalized,
            language,
            channel,
        )

    if restart:
        return _begin_restart(
            sender_id, conversation_id, session.get("language") or language
        )

    state = session.get("state")
    session_language = session.get("language") or language
    metadata = session.get("metadata") or {}

    if state == "awaiting_start":
        save_whatsapp_onboarding(sender_id, "awaiting_language", metadata=metadata)
        return _result(language_menu(), session_language, "awaiting_language")

    if state == "awaiting_language":
        choice = parse_language_option(text)
        if choice is None:
            reply = (
                say(session_language, "invalid_language_choice")
                + "\n\n"
                + language_menu()
            )
            return _result(reply, session_language, "awaiting_language")
        session["language"] = choice
        _persist(
            sender_id,
            "awaiting_business_name",
            session,
            metadata={},
            language=choice,
        )
        save_chat_session(conversation_id, {"language": choice})
        return _result(
            say(choice, "ask_name"),
            choice,
            "awaiting_business_name",
            language=choice,
        )

    if state == "awaiting_business_name":
        name = " ".join(text.split())
        if not name or len(name) > 100:
            return _result(
                say(session_language, "ask_name"),
                session_language,
                "awaiting_business_name",
            )
        session["party_name"] = name
        _persist(
            sender_id,
            "awaiting_gstin",
            session,
            metadata=metadata,
            language=session_language,
        )
        return _result(
            say(session_language, "ask_gstin"),
            session_language,
            "awaiting_gstin",
            party_name=name,
        )

    if state == "awaiting_gstin":
        gstin = re.sub(r"\s+", "", text or "").upper()
        if not GSTIN_PATTERN.fullmatch(gstin) or state_name(gstin[:2]) is None:
            return _result(
                say(session_language, "invalid_gstin"),
                session_language,
                "awaiting_gstin",
                party_name=session.get("party_name"),
            )
        if channel == "simulator":
            owner_phone = sender_id
        else:
            owner_phone = _digits(sender_id) or sender_id
        save_business_profile(
            business_name=session.get("party_name") or "Business",
            gstin=gstin,
            owner_phone=owner_phone,
            status="pending",
        )
        session["gstin"] = gstin
        _persist(
            sender_id,
            "awaiting_bookkeeping",
            session,
            metadata={},
            language=session_language,
        )
        return _result(
            say(session_language, "ask_bookkeeping"),
            session_language,
            "awaiting_bookkeeping",
            party_name=session.get("party_name"),
            gstin=gstin,
        )

    if state == "awaiting_bookkeeping":
        choice = _parse_bookkeeping(text)
        if choice is None:
            return _result(
                say(session_language, "invalid_bookkeeping"),
                session_language,
                "awaiting_bookkeeping",
            )
        if choice == "none":
            reply = say(
                session_language,
                "onboarded_none",
                name=session.get("party_name") or "there",
            )
            return _complete_onboarding(
                sender_id,
                conversation_id,
                session,
                "none",
                reply,
                session_language,
                channel,
            )
        if choice == "tally":
            session["bookkeeping_software"] = "tally"
            session["metadata"] = {}
            _persist(
                sender_id,
                "bookkeeping_tally",
                session,
                metadata={},
                language=session_language,
            )
            setup = begin_tally_setup(
                conversation_id,
                _actor(sender_id, channel),
                session_language,
                preset={
                    "company_name": session.get("party_name"),
                    "company_gstin": session.get("gstin"),
                },
                start_step="voucher_type",
            )
            setup_language = setup.get("language") or session_language
            _persist(
                sender_id,
                "bookkeeping_tally",
                session,
                metadata={},
                language=setup_language,
            )
            reply = (
                say(setup_language, "onboarding_tally_start")
                + "\n\n"
                + setup["reply"]
            )
            return _result(
                reply,
                setup_language,
                "bookkeeping_tally",
                active=True,
                step=setup["data"].get("step"),
            )
        return _start_zoho_oauth(
            sender_id, conversation_id, session, session_language
        )

    if state == "bookkeeping_tally":
        setup = handle_tally_setup_text(
            conversation_id,
            text,
            _actor(sender_id, channel),
            language_hint=None,
        )
        if setup is None:
            session["metadata"] = {}
            session["bookkeeping_software"] = None
            _persist(
                sender_id,
                "awaiting_bookkeeping",
                session,
                metadata={},
                language=session_language,
            )
            return _result(
                say(session_language, "ask_bookkeeping"),
                session_language,
                "awaiting_bookkeeping",
            )
        setup_language = setup.get("language") or session_language
        status = setup["data"].get("status")
        if status == "saved":
            reply = (
                setup["reply"]
                + "\n\n"
                + say(
                    setup_language,
                    "onboarding_complete_tally",
                    name=session.get("party_name") or "there",
                )
            )
            return _complete_onboarding(
                sender_id,
                conversation_id,
                session,
                "tally",
                reply,
                setup_language,
                channel,
            )
        if status == "cancelled":
            session["bookkeeping_software"] = None
            session["metadata"] = {}
            _persist(
                sender_id,
                "awaiting_bookkeeping",
                session,
                metadata={},
                language=setup_language,
            )
            return _result(
                say(setup_language, "tally_setup_cancelled_choose"),
                setup_language,
                "awaiting_bookkeeping",
                bookkeeping_software=None,
            )
        _persist(
            sender_id,
            "bookkeeping_tally",
            session,
            metadata={},
            language=setup_language,
        )
        return _result(
            setup["reply"],
            setup_language,
            "bookkeeping_tally",
            step=setup["data"].get("step"),
        )

    if state in {
        "bookkeeping_zoho_oauth",
        "bookkeeping_zoho_org",
        "bookkeeping_zoho_purchase",
        "bookkeeping_zoho_tax",
        "bookkeeping_zoho_review",
    }:
        return _handle_zoho_state(
            sender_id,
            conversation_id,
            session,
            state,
            text,
            session_language,
            channel,
        )

    return _begin_restart(sender_id, conversation_id, session_language)
