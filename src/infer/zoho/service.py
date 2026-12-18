"""Zoho Books connection, mapping, preview, and idempotent bill push service."""

import logging
import secrets
from datetime import UTC, date, datetime, timedelta

import psycopg

from infer.config import get_settings
from infer.database import (
    consume_zoho_oauth_state,
    create_zoho_push,
    delete_zoho_contact_link,
    disconnect_zoho_connection,
    get_approval_run_detail,
    get_posted_invoice_by_number,
    get_zoho_connection,
    get_zoho_contact_link,
    get_zoho_created_push,
    get_zoho_settings,
    insert_audit_event,
    list_zoho_pushes,
    mark_zoho_connection_error,
    save_zoho_connection,
    save_zoho_contact_link,
    save_zoho_oauth_state,
    update_zoho_organization,
    update_zoho_tokens,
)
from infer.database import save_zoho_settings as save_zoho_settings_db
from infer.privacy.crypto import (
    PrivacyConfigError,
    decrypt_text,
    encrypt_text,
    encryption_enabled,
)
from infer.rules.gst_rules import GSTIN_PATTERN
from infer.tally.mapping import supplier_key
from infer.zoho.bills import BillBuildError, build_bill_payload
from infer.zoho.client import ZohoClient
from infer.zoho.config import (
    REQUIRED_ENV,
    SCOPES,
    ZohoConfig,
    authorize_url,
    bill_url,
    get_zoho_config,
    require_zoho_configured,
)
from infer.zoho.eligibility import check_zoho_bill_eligibility
from infer.zoho.errors import (
    ZohoAlreadyPushed,
    ZohoAPIError,
    ZohoAuthError,
    ZohoBlocked,
    ZohoConfigError,
    ZohoConnectionError,
    ZohoEncryptionRequired,
    ZohoError,
    ZohoNotConnected,
    ZohoRateLimitError,
    ZohoRunNotFound,
    ZohoValidationError,
)
from infer.zoho.mapping import (
    matching_contacts,
    normalise_tax_map,
)

logger = logging.getLogger(__name__)

TOKEN_REFRESH_WINDOW = timedelta(seconds=120)
_ACCESS_CONTEXT = b"access"
_REFRESH_CONTEXT = b"refresh"


def _zoho_demo_mode_enabled() -> bool:
    """Allow the synthetic demo to push into a non-GST Zoho sandbox only."""
    settings = get_settings()
    environment = (settings.app_env or "local").strip().lower()
    return bool(
        settings.zoho_demo_mode
        and environment in {"local", "development", "demo", "test"}
    )


def _encryption_ready() -> bool:
    try:
        return encryption_enabled()
    except PrivacyConfigError:
        return False


def _encrypt_token(token: str, context: bytes) -> bytes:
    payload = encrypt_text(token, "zoho-oauth", context)
    if payload is None:
        raise ZohoEncryptionRequired(
            "Enable privacy encryption (PRIVACY_ENCRYPTION_ENABLED with "
            "PRIVACY_MASTER_KEY) before connecting Zoho Books."
        )
    return payload


def _decrypt_token(payload: bytes | None, context: bytes) -> str | None:
    if not payload:
        return None
    try:
        return decrypt_text(payload, "zoho-oauth", context)
    except PrivacyConfigError as error:
        raise ZohoEncryptionRequired(
            "Zoho Books tokens cannot be decrypted. Check PRIVACY_MASTER_KEY or reconnect."
        ) from error


def _config_or_error() -> tuple[ZohoConfig | None, str | None]:
    try:
        return get_zoho_config(), None
    except ZohoConfigError as error:
        return None, str(error)


def _with_bill_url(push: dict | None, config: ZohoConfig | None, organization_id: str | None) -> dict | None:
    if not push:
        return None
    record = dict(push)
    if (
        push.get("status") == "created"
        and push.get("zoho_bill_id")
        and config is not None
        and (push.get("organization_id") or organization_id)
    ):
        record["bill_url"] = bill_url(
            config,
            str(push.get("organization_id") or organization_id),
            str(push["zoho_bill_id"]),
        )
    else:
        record["bill_url"] = None
    return record


def _missing_connection_scopes(
    connection: dict | None, config: ZohoConfig | None
) -> list[str]:
    if not connection or not config or not connection.get("scope"):
        return []
    granted = set(str(connection.get("scope") or "").split())
    return [scope for scope in config.scopes if scope not in granted]


def get_zoho_status() -> dict:
    settings = get_settings()
    config, config_error = _config_or_error()
    connection = get_zoho_connection()
    zoho_settings = get_zoho_settings()
    encryption_ready = _encryption_ready()
    status = connection.get("status") if connection else "disconnected"
    missing_scopes = _missing_connection_scopes(connection, config)
    if status == "connected" and missing_scopes:
        status = "needs_reauth"
    last_error = connection.get("last_error") if connection else None
    if missing_scopes and status == "needs_reauth" and not last_error:
        last_error = (
            "Zoho Books needs to be reconnected to grant the required permissions."
        )
    return {
        "configured": bool(config and config.configured),
        "encryption_ready": encryption_ready,
        "connected": status == "connected",
        "connection_status": status,
        "data_center": config.data_center if config else (settings.zoho_data_center or "in"),
        "missing_env": config.missing_env if config else list(REQUIRED_ENV),
        "config_error": config_error,
        "organization_id": connection.get("organization_id") if connection else None,
        "organization_name": connection.get("organization_name") if connection else None,
        "organizations": connection.get("organizations") if connection else [],
        "token_expires_at": connection.get("token_expires_at") if connection else None,
        "last_error": last_error,
        "missing_scopes": missing_scopes,
        "scopes": list(config.scopes) if config else list(SCOPES),
        "settings": zoho_settings,
    }


def start_zoho_oauth(
    flow: str = "settings", conversation_id: str | None = None
) -> dict:
    config = get_zoho_config()
    require_zoho_configured(config)
    if not _encryption_ready():
        raise ZohoEncryptionRequired(
            "Enable privacy encryption (PRIVACY_ENCRYPTION_ENABLED with "
            "PRIVACY_MASTER_KEY) before connecting Zoho Books."
        )
    state = secrets.token_urlsafe(32)
    save_zoho_oauth_state(
        state,
        config.data_center,
        flow=flow,
        conversation_id=conversation_id,
    )
    return {
        "authorize_url": authorize_url(config, state),
        "data_center": config.data_center,
        "flow": flow,
    }


def _settings_redirect(flag: str | None = None) -> str:
    base = get_settings().frontend_url.rstrip("/") + "/settings"
    if flag:
        return f"{base}?zoho={flag}#zoho"
    return f"{base}#zoho"


def _onboarding_redirect(flag: str | None = None) -> str:
    base = get_settings().frontend_url.rstrip("/") + "/zoho/connected"
    if flag:
        return f"{base}?status={flag}"
    return base


def complete_zoho_oauth(code: str | None, state: str | None, error: str | None = None) -> str:
    """Exchange the authorization code and store encrypted tokens; returns frontend redirect URL."""
    state_record = consume_zoho_oauth_state(state) if state else None
    flow = (state_record or {}).get("flow") or "settings"

    def redirect(flag: str | None) -> str:
        if flow == "onboarding":
            return _onboarding_redirect(flag)
        return _settings_redirect(flag)

    if error or not state_record:
        return redirect("error")
    config, _ = _config_or_error()
    if config is None or not config.configured or not _encryption_ready():
        return redirect("error")
    if state_record.get("data_center") != config.data_center or not code:
        return redirect("error")

    client = ZohoClient(config)
    try:
        token_data = client.exchange_code(code)
        access_token = token_data.get("access_token")
        if not access_token:
            raise ZohoAuthError("Zoho did not return an access token.")
        refresh_token = token_data.get("refresh_token")
        expires_in = int(token_data.get("expires_in") or 3600)
        expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
        organizations_raw = client.list_organizations(access_token)
        organizations = [
            {
                "organization_id": str(item.get("organization_id") or ""),
                "organization_name": item.get("name")
                or item.get("organization_name")
                or "",
            }
            for item in organizations_raw
            if item.get("organization_id")
        ]
        selected = organizations[0] if len(organizations) == 1 else None
        save_zoho_connection(
            data_center=config.data_center,
            organizations=organizations,
            organization_id=selected["organization_id"] if selected else None,
            organization_name=selected["organization_name"] if selected else None,
            access_token_enc=_encrypt_token(str(access_token), _ACCESS_CONTEXT),
            refresh_token_enc=(
                _encrypt_token(str(refresh_token), _REFRESH_CONTEXT)
                if refresh_token
                else None
            ),
            token_expires_at=expires_at,
            scope=token_data.get("scope"),
            actor="dashboard_operator",
        )
    except (ZohoError, PrivacyConfigError, ValueError) as caught:
        logger.warning(
            "Zoho OAuth callback failed: %s: %s",
            type(caught).__name__,
            str(caught)[:300],
        )
        return redirect("error")
    return redirect("connected")


def disconnect_zoho(actor: str = "dashboard_operator") -> dict:
    connection = get_zoho_connection(include_tokens=True)
    if connection and connection.get("refresh_token_enc"):
        try:
            config = get_zoho_config()
            if config.configured:
                token = _decrypt_token(connection["refresh_token_enc"], _REFRESH_CONTEXT)
                if token:
                    ZohoClient(config).revoke_token(token)
        except (ZohoError, PrivacyConfigError):
            pass
    disconnect_zoho_connection(actor)
    return get_zoho_status()


def get_zoho_masters() -> dict:
    def fetch(client: ZohoClient, access_token: str, organization_id: str) -> dict:
        accounts_raw = client.list_chart_of_accounts(access_token, organization_id)
        taxes_raw = client.list_taxes(access_token, organization_id)
        accounts = [
            {
                "account_id": str(item.get("account_id") or ""),
                "account_name": item.get("account_name") or "",
                "account_type": item.get("account_type") or "",
                "is_active": item.get("is_active", True),
            }
            for item in accounts_raw
            if item.get("account_id")
        ]
        taxes = [
            {
                "tax_id": str(item.get("tax_id") or ""),
                "tax_name": item.get("tax_name") or "",
                "tax_percentage": item.get("tax_percentage"),
                "tax_type": item.get("tax_type") or "",
            }
            for item in taxes_raw
            if item.get("tax_id")
        ]
        accounts.sort(key=lambda item: str(item["account_name"]).casefold())
        taxes.sort(key=lambda item: str(item["tax_name"]).casefold())
        return {"accounts": accounts, "taxes": taxes}

    return _with_access_token(fetch)


def save_zoho_mapping(payload: dict, actor: str = "dashboard_operator") -> dict:
    connection = get_zoho_connection()
    if connection is None:
        raise ZohoNotConnected("Connect Zoho Books first.")
    organization_id = str(payload.get("organization_id") or "").strip()
    organization_name = connection.get("organization_name")
    if organization_id:
        organizations = connection.get("organizations") or []
        matched = next(
            (
                org
                for org in organizations
                if str(org.get("organization_id")) == organization_id
            ),
            None,
        )
        if organizations and matched is None:
            raise ZohoValidationError(
                "Choose an organization from the connected Zoho Books account."
            )
        organization_name = (
            matched.get("organization_name") if matched else organization_name
        )
        update_zoho_organization(organization_id, organization_name, actor)
    current = get_zoho_settings()
    org_changed = bool(
        organization_id
        and connection.get("organization_id")
        and organization_id != connection.get("organization_id")
    )

    def pick(field: str):
        if field in payload:
            return payload.get(field)
        if org_changed and field in {
            "purchase_account_id",
            "purchase_account_name",
            "freight_account_id",
            "other_charges_account_id",
            "cess_account_id",
            "tax_map",
        }:
            return {} if field == "tax_map" else None
        return current.get(field)

    tax_map = normalise_tax_map(pick("tax_map"))
    company_gstin = str(pick("company_gstin") or "").strip().upper() or None
    if company_gstin and not GSTIN_PATTERN.fullmatch(company_gstin):
        raise ZohoValidationError(
            "Company GSTIN must be a valid 15-character GSTIN."
        )
    saved = save_zoho_settings_db(
        {
            "purchase_account_id": pick("purchase_account_id"),
            "purchase_account_name": pick("purchase_account_name"),
            "freight_account_id": pick("freight_account_id"),
            "other_charges_account_id": pick("other_charges_account_id"),
            "cess_account_id": pick("cess_account_id"),
            "tax_map": tax_map,
            "company_gstin": company_gstin,
        },
        actor,
    )
    return {"settings": saved, "status": get_zoho_status()}


def _parse_expiry(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _expires_soon(value: str | None) -> bool:
    expiry = _parse_expiry(value)
    return expiry is None or expiry <= datetime.now(UTC) + TOKEN_REFRESH_WINDOW


def _refresh_tokens(client: ZohoClient, refresh_token: str | None) -> str:
    if not refresh_token:
        mark_zoho_connection_error(
            "Zoho Books refresh token is missing. Reconnect in Settings → Zoho Books."
        )
        raise ZohoAuthError(
            "Zoho Books authorization expired. Reconnect in Settings → Zoho Books."
        )
    try:
        data = client.refresh_access_token(refresh_token)
    except ZohoRateLimitError:
        raise
    except ZohoConnectionError:
        raise
    except ZohoError as caught:
        message = "Zoho Books authorization expired. Reconnect in Settings → Zoho Books."
        mark_zoho_connection_error(message)
        raise ZohoAuthError(message) from caught
    access_token = data.get("access_token")
    if not access_token:
        message = "Zoho Books did not return a refreshed access token. Reconnect in Settings → Zoho Books."
        mark_zoho_connection_error(message)
        raise ZohoAuthError(message)
    expires_in = int(data.get("expires_in") or 3600)
    expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
    new_refresh = data.get("refresh_token")
    try:
        update_zoho_tokens(
            access_token_enc=_encrypt_token(str(access_token), _ACCESS_CONTEXT),
            refresh_token_enc=(
                _encrypt_token(str(new_refresh), _REFRESH_CONTEXT)
                if new_refresh
                else None
            ),
            token_expires_at=expires_at,
            scope=data.get("scope"),
        )
    except PrivacyConfigError as caught:
        raise ZohoEncryptionRequired(
            "Cannot store the refreshed Zoho Books token because encryption is not ready."
        ) from caught
    return str(access_token)


def _with_access_token(callback):
    connection = get_zoho_connection(include_tokens=True)
    if connection is None or connection.get("status") == "disconnected":
        raise ZohoNotConnected(
            "Zoho Books is not connected. Connect it in Settings → Zoho Books."
        )
    if connection.get("status") == "needs_reauth":
        raise ZohoAuthError(
            "Zoho Books authorization expired. Reconnect in Settings → Zoho Books."
        )
    organization_id = str(connection.get("organization_id") or "").strip()
    if not organization_id:
        raise ZohoValidationError(
            "Select a Zoho Books organization in Settings → Zoho Books."
        )
    config = get_zoho_config()
    require_zoho_configured(config)
    if _missing_connection_scopes(connection, config):
        raise ZohoAuthError(
            "Zoho Books needs to be reconnected to grant the required permissions."
        )
    if not _encryption_ready():
        raise ZohoEncryptionRequired(
            "Enable privacy encryption (PRIVACY_ENCRYPTION_ENABLED with "
            "PRIVACY_MASTER_KEY) before using Zoho Books."
        )
    client = ZohoClient(config)
    access_token = _decrypt_token(connection.get("access_token_enc"), _ACCESS_CONTEXT)
    refresh_token = _decrypt_token(
        connection.get("refresh_token_enc"), _REFRESH_CONTEXT
    )
    if not access_token or _expires_soon(connection.get("token_expires_at")):
        access_token = _refresh_tokens(client, refresh_token)
    try:
        return callback(client, access_token, organization_id)
    except ZohoAuthError:
        refreshed = _refresh_tokens(client, refresh_token)
        return callback(client, refreshed, organization_id)


def _dedupe_contacts(contacts: list[dict]) -> list[dict]:
    seen: set[str] = set()
    unique: list[dict] = []
    for contact in contacts:
        key = str(contact.get("contact_id") or contact.get("contact_name"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(contact)
    return unique


def _is_invalid_gst_element(error: ZohoAPIError) -> bool:
    message = str(error).casefold()
    return "invalid element" in message and any(
        field in message
        for field in (
            "gst_no",
            "gst_treatment",
            "place_of_supply",
            "place_of_contact",
            "hsn_or_sac",
        )
    )


def _without_gst_elements(payload: dict) -> dict:
    cleaned = {
        key: value
        for key, value in payload.items()
        if key not in {"gst_treatment", "place_of_supply"}
    }
    line_items = payload.get("line_items")
    if isinstance(line_items, list):
        cleaned["line_items"] = [
            {
                key: value
                for key, value in line.items()
                if key != "hsn_or_sac"
            }
            if isinstance(line, dict)
            else line
            for line in line_items
        ]
    return cleaned


def _organization_gst_registered(
    client: ZohoClient,
    access_token: str,
    organization_id: str,
) -> bool | None:
    getter = getattr(client, "get_organization", None)
    if getter is None:
        return None
    try:
        organization = getter(access_token, organization_id)
    except ZohoAPIError:
        return None
    value = organization.get("is_registered_for_gst")
    if value is None:
        return None
    return bool(value)


def _non_gst_blocker(invoice) -> str | None:
    if not invoice.tax_amount and not invoice.supplier_gstin:
        return None
    return (
        "This Zoho Books organization is not GST-registered. Enable GST under "
        "Settings → Taxes → GST in Zoho Books, then retry the push."
    )


def _audit_zoho_demo_bypass(
    run_id: str,
    organization_id: str,
    invoice,
) -> None:
    insert_audit_event(
        run_id,
        "demo_zoho_non_gst_bypass",
        {
            "demo_only": True,
            "flag": "ZOHO_DEMO_MODE",
            "organization_id": organization_id,
            "supplier_name": invoice.supplier_name,
            "invoice_number": invoice.invoice_number,
            "tax_total": str(invoice.tax_amount),
            "reason": (
                "Zoho demo mode is enabled; the non-GST organization was "
                "accepted for synthetic demo data and GST was posted as a "
                "non-tax demo line."
            ),
        },
    )


def _find_vendor(
    client: ZohoClient,
    access_token: str,
    organization_id: str,
    supplier_name: str,
    supplier_gstin: str | None,
    *,
    create: bool,
) -> dict:
    key = supplier_key(supplier_name) or supplier_name.casefold()
    link = get_zoho_contact_link(key)
    if link:
        try:
            contact = client.get_contact(
                access_token, organization_id, link["zoho_contact_id"]
            )
        except ZohoAPIError as caught:
            if caught.status_code == 404:
                delete_zoho_contact_link(key)
            else:
                raise
        else:
            return {
                "status": "linked",
                "contact_id": str(
                    contact.get("contact_id") or link["zoho_contact_id"]
                ),
                "contact_name": contact.get("contact_name")
                or link.get("zoho_contact_name")
                or supplier_name,
                "supplier_name": supplier_name,
                "gst_no": contact.get("gst_no") or supplier_gstin,
            }

    contacts = client.list_contacts(
        access_token, organization_id, search_text=supplier_name
    )
    matches = matching_contacts(contacts, supplier_name, supplier_gstin)
    if not matches and supplier_gstin:
        more = client.list_contacts(
            access_token, organization_id, search_text=supplier_gstin
        )
        matches = matching_contacts(more, supplier_name, supplier_gstin)
    matches = _dedupe_contacts(matches)

    if len(matches) == 1:
        contact = matches[0]
        contact_id = str(contact.get("contact_id") or "")
        contact_name = str(contact.get("contact_name") or supplier_name)
        save_zoho_contact_link(
            supplier_key_value=key,
            supplier_name=supplier_name,
            zoho_contact_id=contact_id,
            zoho_contact_name=contact_name,
            gst_no=contact.get("gst_no") or supplier_gstin,
            created=False,
        )
        return {
            "status": "existing",
            "contact_id": contact_id,
            "contact_name": contact_name,
            "supplier_name": supplier_name,
            "gst_no": contact.get("gst_no") or supplier_gstin,
        }
    if len(matches) > 1:
        return {
            "status": "ambiguous",
            "contact_id": None,
            "contact_name": None,
            "supplier_name": supplier_name,
            "candidates": [
                {
                    "contact_id": str(item.get("contact_id") or ""),
                    "contact_name": item.get("contact_name") or "",
                    "gst_no": item.get("gst_no"),
                }
                for item in matches
            ],
        }
    if not create:
        return {
            "status": "new",
            "contact_id": None,
            "contact_name": supplier_name,
            "supplier_name": supplier_name,
            "gst_no": supplier_gstin,
        }

    payload: dict = {"contact_name": supplier_name, "contact_type": "vendor"}
    if supplier_gstin:
        payload["gst_no"] = supplier_gstin
        payload["gst_treatment"] = "business_gst"
    try:
        created = client.create_contact(access_token, organization_id, payload)
    except ZohoAPIError as caught:
        if not supplier_gstin or not _is_invalid_gst_element(caught):
            raise
        fallback_payload = {
            key: value
            for key, value in payload.items()
            if key not in {"gst_no", "gst_treatment"}
        }
        created = client.create_contact(
            access_token, organization_id, fallback_payload
        )
    contact_id = str(created.get("contact_id") or "")
    if not contact_id:
        raise ZohoAPIError("Zoho Books created a contact without returning a contact ID.")
    save_zoho_contact_link(
        supplier_key_value=key,
        supplier_name=supplier_name,
        zoho_contact_id=contact_id,
        zoho_contact_name=str(created.get("contact_name") or supplier_name),
        gst_no=created.get("gst_no") or supplier_gstin,
        created=True,
    )
    return {
        "status": "created",
        "contact_id": contact_id,
        "contact_name": str(created.get("contact_name") or supplier_name),
        "supplier_name": supplier_name,
        "gst_no": created.get("gst_no") or supplier_gstin,
    }


def _invoice_due_date(invoice_number: str | None) -> date | None:
    if not invoice_number:
        return None
    try:
        row = get_posted_invoice_by_number(invoice_number)
    except psycopg.Error:
        return None
    due = (row or {}).get("due_date")
    if not due:
        return None
    try:
        return date.fromisoformat(str(due)[:10])
    except ValueError:
        return None


def preview_zoho_bill(run_id: str) -> dict:
    run = get_approval_run_detail(run_id)
    if run is None:
        raise ZohoRunNotFound(f"Unknown run: {run_id}")
    config, config_error = _config_or_error()
    encryption_ready = _encryption_ready()
    connection = get_zoho_connection()
    connected = bool(connection and connection.get("status") == "connected")
    organization_id = (
        str(connection.get("organization_id") or "") if connection else ""
    ) or None
    zoho_settings = get_zoho_settings()
    company_gstin = zoho_settings.get("company_gstin")
    existing_push = (
        get_zoho_created_push(run_id, organization_id)
        if connected and organization_id
        else None
    )
    eligibility = check_zoho_bill_eligibility(
        run,
        zoho_settings,
        company_gstin=company_gstin,
        connected=connected,
        existing_push=existing_push,
    )
    blockers = list(eligibility.blockers)
    warnings = list(eligibility.warnings)

    if _zoho_demo_mode_enabled():
        warnings.append(
            "Zoho demo mode is enabled. GST registration validation is bypassed "
            "for synthetic demo data only."
        )

    if connection and connection.get("status") == "needs_reauth":
        message = (
            "Zoho Books authorization expired. Reconnect in Settings → Zoho Books."
        )
        if message not in blockers:
            blockers.insert(0, message)
    if config is None or not config.configured:
        message = config_error or (
            "Zoho Books is not configured. Set ZOHO_CLIENT_ID, "
            "ZOHO_CLIENT_SECRET, and ZOHO_REDIRECT_URI."
        )
        if message not in blockers:
            blockers.insert(0, message)
    if not encryption_ready:
        message = (
            "Enable privacy encryption (PRIVACY_ENCRYPTION_ENABLED with "
            "PRIVACY_MASTER_KEY) before connecting Zoho Books."
        )
        if message not in blockers:
            blockers.insert(0, message)
    if connected and not organization_id:
        blockers.append(
            "Select a Zoho Books organization in Settings → Zoho Books."
        )

    vendor = None
    preview = None
    if (
        connected
        and organization_id
        and config is not None
        and config.configured
        and encryption_ready
    ):
        supplier_name = str(
            (run.get("candidate") or {}).get("supplier_name") or ""
        ).strip()
        supplier_gstin = (run.get("candidate") or {}).get("supplier_gstin")
        gst_registered: bool | None = None

        def fetch_vendor(client: ZohoClient, access_token: str, org_id: str) -> dict:
            nonlocal gst_registered
            if eligibility.invoice is not None and gst_registered is None:
                gst_registered = _organization_gst_registered(
                    client, access_token, org_id
                )
                if gst_registered is False and not _zoho_demo_mode_enabled():
                    gst_blocker = _non_gst_blocker(eligibility.invoice)
                    if gst_blocker and gst_blocker not in blockers:
                        blockers.append(gst_blocker)
            return _find_vendor(
                client,
                access_token,
                org_id,
                supplier_name,
                supplier_gstin,
                create=False,
            )

        try:
            vendor = _with_access_token(fetch_vendor)
        except ZohoError as caught:
            blockers.append(str(caught))
        demo_non_gst = gst_registered is False and _zoho_demo_mode_enabled()
        if demo_non_gst:
            warnings.append(
                "Zoho demo mode: non-GST organization accepted; GST will be "
                "posted as a non-tax demo line instead of a Zoho tax."
            )
        if vendor:
            if vendor.get("status") == "ambiguous":
                candidates = ", ".join(
                    f"{item.get('contact_name')} ({item.get('contact_id')})"
                    for item in vendor.get("candidates") or []
                )
                blockers.append(
                    "Multiple Zoho Books vendors match this supplier"
                    + (f": {candidates}." if candidates else ".")
                    + " Clean up the duplicate vendors in Zoho Books before pushing."
                )
            elif vendor.get("status") == "new":
                warnings.append("A new vendor contact will be created in Zoho Books.")
            if eligibility.invoice is not None and not existing_push and not blockers:
                try:
                    _, preview = build_bill_payload(
                        eligibility.invoice,
                        run_id=run_id,
                        vendor_id=str(vendor.get("contact_id") or "new-vendor"),
                        zoho_settings=zoho_settings,
                        company_gstin=company_gstin,
                        due_date=_invoice_due_date(eligibility.invoice.invoice_number),
                        demo_non_gst=demo_non_gst,
                    )
                    preview["vendor_id"] = vendor.get("contact_id")
                    preview["vendor_name"] = vendor.get("contact_name")
                    preview["vendor_status"] = vendor.get("status")
                except BillBuildError as caught:
                    if str(caught) not in blockers:
                        blockers.append(str(caught))

    pushes = [
        _with_bill_url(push, config, organization_id)
        for push in list_zoho_pushes(run_id)
    ]
    return {
        "run_id": run_id,
        "configured": bool(config and config.configured),
        "encryption_ready": encryption_ready,
        "connected": connected,
        "organization_id": organization_id,
        "organization_name": connection.get("organization_name")
        if connection
        else None,
        "data_center": config.data_center if config else None,
        "eligible": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "preview": preview,
        "vendor": vendor,
        "existing_push": _with_bill_url(existing_push, config, organization_id),
        "pushes": pushes,
        "demo_mode": _zoho_demo_mode_enabled(),
    }


def push_zoho_bill(run_id: str, actor: str = "dashboard_operator") -> dict:
    run = get_approval_run_detail(run_id)
    if run is None:
        raise ZohoRunNotFound(f"Unknown run: {run_id}")
    config = get_zoho_config()
    require_zoho_configured(config)
    if not _encryption_ready():
        raise ZohoEncryptionRequired(
            "Enable privacy encryption (PRIVACY_ENCRYPTION_ENABLED with "
            "PRIVACY_MASTER_KEY) before connecting Zoho Books."
        )
    connection = get_zoho_connection()
    if connection is None or connection.get("status") == "disconnected":
        raise ZohoNotConnected(
            "Zoho Books is not connected. Connect it in Settings → Zoho Books."
        )
    if connection.get("status") == "needs_reauth":
        raise ZohoAuthError(
            "Zoho Books authorization expired. Reconnect in Settings → Zoho Books."
        )
    organization_id = str(connection.get("organization_id") or "").strip()
    if not organization_id:
        raise ZohoValidationError(
            "Select a Zoho Books organization in Settings → Zoho Books."
        )
    existing = get_zoho_created_push(run_id, organization_id)
    if existing:
        raise ZohoAlreadyPushed(_with_bill_url(existing, config, organization_id) or existing)
    zoho_settings = get_zoho_settings()
    eligibility = check_zoho_bill_eligibility(
        run,
        zoho_settings,
        company_gstin=zoho_settings.get("company_gstin"),
        connected=True,
    )
    if not eligibility.eligible or eligibility.invoice is None:
        raise ZohoBlocked(eligibility.blockers, eligibility.warnings)
    invoice = eligibility.invoice
    supplier_name = invoice.supplier_name
    supplier_gstin = invoice.supplier_gstin

    def perform(client: ZohoClient, access_token: str, org_id: str) -> dict:
        gst_registered = _organization_gst_registered(
            client, access_token, org_id
        )
        demo_non_gst = gst_registered is False and _zoho_demo_mode_enabled()
        if gst_registered is False and not demo_non_gst:
            gst_blocker = _non_gst_blocker(invoice)
            if gst_blocker:
                raise ZohoBlocked([gst_blocker])
        if demo_non_gst:
            _audit_zoho_demo_bypass(run_id, org_id, invoice)
        vendor = _find_vendor(
            client,
            access_token,
            org_id,
            supplier_name,
            supplier_gstin,
            create=True,
        )
        if vendor.get("status") == "ambiguous" or not vendor.get("contact_id"):
            raise ZohoBlocked(
                [
                    (
                        "Multiple Zoho Books vendors match this supplier. "
                        "Clean up the duplicates in Zoho Books before pushing."
                    )
                ]
            )
        payload, preview = build_bill_payload(
            invoice,
            run_id=run_id,
            vendor_id=str(vendor["contact_id"]),
            zoho_settings=zoho_settings,
            company_gstin=zoho_settings.get("company_gstin"),
            due_date=_invoice_due_date(invoice.invoice_number),
            demo_non_gst=demo_non_gst,
        )
        preview["vendor_id"] = vendor["contact_id"]
        preview["vendor_name"] = vendor["contact_name"]
        preview["demo_mode"] = _zoho_demo_mode_enabled()
        preview["demo_non_gst"] = demo_non_gst

        existing_bills = client.list_bills(
            access_token,
            org_id,
            bill_number=invoice.invoice_number,
            vendor_id=str(vendor["contact_id"]),
        )
        match = next(
            (
                bill
                for bill in existing_bills
                if str(bill.get("bill_number") or "").casefold()
                == invoice.invoice_number.casefold()
                and (
                    not bill.get("vendor_id")
                    or str(bill.get("vendor_id")) == str(vendor["contact_id"])
                )
            ),
            None,
        )
        if match:
            bill_id = str(match.get("bill_id") or match.get("bill_number") or "")
            push = create_zoho_push(
                run_id=run_id,
                organization_id=org_id,
                status="created",
                zoho_bill_id=bill_id,
                bill_number=str(
                    match.get("bill_number") or invoice.invoice_number
                ),
                request_summary=preview,
                response_summary={
                    "bill_id": bill_id,
                    "bill_number": match.get("bill_number"),
                    "status": match.get("status"),
                    "total": match.get("total"),
                    "reconciled": True,
                },
                actor=actor,
            )
            if push.get("duplicate"):
                raise ZohoAlreadyPushed(_with_bill_url(push, config, org_id) or push)
            return {
                "run_id": run_id,
                "status": "created",
                "reconciled": True,
                "push": _with_bill_url(push, config, org_id),
                "bill_url": (_with_bill_url(push, config, org_id) or {}).get("bill_url"),
                "preview": preview,
                "demo_mode": _zoho_demo_mode_enabled(),
                "demo_non_gst": demo_non_gst,
            }

        try:
            try:
                created = client.create_bill(access_token, org_id, payload)
            except ZohoAPIError as caught:
                if not _is_invalid_gst_element(caught):
                    raise
                fallback_payload = _without_gst_elements(payload)
                if fallback_payload == payload:
                    raise
                created = client.create_bill(
                    access_token, org_id, fallback_payload
                )
            bill_id = str(created.get("bill_id") or "")
            if not bill_id:
                raise ZohoAPIError(
                    "Zoho Books created a bill without returning a bill ID."
                )
        except (ZohoAPIError, ZohoConnectionError) as caught:
            create_zoho_push(
                run_id=run_id,
                organization_id=org_id,
                status="failed",
                error=str(caught),
                request_summary=preview,
                response_summary={
                    "error": str(caught),
                    "status_code": getattr(caught, "status_code", None),
                },
                actor=actor,
            )
            raise
        response_summary = {
            "bill_id": bill_id,
            "bill_number": created.get("bill_number") or invoice.invoice_number,
            "status": created.get("status"),
            "total": created.get("total"),
            "vendor_name": created.get("vendor_name"),
            "date": created.get("date"),
        }
        push = create_zoho_push(
            run_id=run_id,
            organization_id=org_id,
            status="created",
            zoho_bill_id=bill_id,
            bill_number=str(created.get("bill_number") or invoice.invoice_number),
            request_summary=preview,
            response_summary=response_summary,
            actor=actor,
        )
        if push.get("duplicate"):
            raise ZohoAlreadyPushed(_with_bill_url(push, config, org_id) or push)
        push_with_url = _with_bill_url(push, config, org_id)
        return {
            "run_id": run_id,
            "status": "created",
            "reconciled": False,
            "push": push_with_url,
            "bill_url": (push_with_url or {}).get("bill_url"),
            "preview": preview,
            "demo_mode": _zoho_demo_mode_enabled(),
            "demo_non_gst": demo_non_gst,
        }

    return _with_access_token(perform)
