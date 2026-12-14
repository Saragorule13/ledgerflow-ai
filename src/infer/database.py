import hashlib
import json
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta

import psycopg
from psycopg import errors as psycopg_errors
from psycopg.types.json import Json

from infer.config import get_settings
from infer.privacy.crypto import (
    decrypt_text,
    encrypt_text,
    hmac_hex,
    sha256_hex,
    verify_hmac,
)
from infer.privacy.pii import redact, redact_payload

AUDIT_SEED = hashlib.sha256(b"ledgerflow-audit-v1").hexdigest()


def _psycopg_url(database_url: str) -> str:
    """Convert SQLAlchemy driver URLs into psycopg-compatible URLs."""
    for sqlalchemy_scheme in (
        "postgresql+psycopg://",
        "postgresql+psycopg2://",
    ):
        if database_url.startswith(sqlalchemy_scheme):
            return "postgresql://" + database_url.removeprefix(sqlalchemy_scheme)
    return database_url


def get_connection() -> psycopg.Connection:
    return psycopg.connect(_psycopg_url(get_settings().database_url))


def _audit_canonical(
    run_id: str,
    event_type: str,
    payload: dict,
    created_at: datetime,
    prev_hash: str,
) -> str:
    return json.dumps(
        {
            "run_id": run_id,
            "event_type": event_type,
            "payload": payload,
            "created_at": created_at.astimezone(UTC).isoformat(),
            "prev_hash": prev_hash,
            "chain_version": 1,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def insert_audit_event(
    run_id: str,
    event_type: str,
    payload: dict,
    cursor=None,
) -> dict:
    """Insert a redacted, hash-chained, HMAC-signed audit event."""
    safe_payload = redact_payload(payload or {}, purpose="storage", use_sie=False)
    created_at = datetime.now(UTC)

    def write(cur) -> dict:
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtext('ledgerflow_audit')::bigint)"
        )
        cur.execute(
            """
            SELECT event_hash
            FROM audit_events
            WHERE chain_version = 1
            ORDER BY id DESC
            LIMIT 1
            """
        )
        row = cur.fetchone()
        prev_hash = row[0] if row and row[0] else AUDIT_SEED
        canonical = _audit_canonical(
            run_id, event_type, safe_payload, created_at, prev_hash
        )
        event_hash = sha256_hex(canonical)
        cur.execute(
            """
            INSERT INTO audit_events
                (run_id, event_type, payload, created_at, prev_hash,
                 event_hash, event_hmac, key_version, chain_version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1)
            RETURNING id
            """,
            (
                run_id,
                event_type,
                Json(safe_payload),
                created_at,
                prev_hash,
                event_hash,
                hmac_hex(event_hash, "audit-hmac"),
                get_settings().privacy_key_version,
            ),
        )
        event_id = cur.fetchone()[0]
        return {
            "id": event_id,
            "run_id": run_id,
            "event_type": event_type,
            "payload": safe_payload,
            "created_at": created_at.isoformat(),
            "prev_hash": prev_hash,
            "event_hash": event_hash,
        }

    if cursor is not None:
        return write(cursor)
    with get_connection() as connection:
        with connection.cursor() as cur:
            event = write(cur)
        connection.commit()
    return event


def verify_audit_chain(limit: int | None = None) -> dict:
    query = """
        SELECT id, run_id, event_type, payload, created_at,
               prev_hash, event_hash, event_hmac, key_version
        FROM audit_events
        WHERE chain_version = 1
        ORDER BY id
    """
    parameters: list = []
    if limit:
        query += " LIMIT %s"
        parameters.append(limit)
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(query, parameters)
        rows = cursor.fetchall()
        cursor.execute(
            "SELECT COUNT(*) FROM audit_events WHERE chain_version = 0"
        )
        legacy = cursor.fetchone()[0]

    previous = AUDIT_SEED
    for index, row in enumerate(rows, start=1):
        event_id, run_id, event_type, payload, created_at, prev_hash, event_hash, event_hmac, key_version = row
        canonical = _audit_canonical(
            run_id, event_type, payload or {}, created_at, prev_hash or ""
        )
        expected_hash = sha256_hex(canonical)
        if (
            prev_hash != previous
            or event_hash != expected_hash
            or not verify_hmac(expected_hash, event_hmac, "audit-hmac")
        ):
            return {
                "valid": False,
                "checked": index,
                "legacy": legacy,
                "first_invalid": event_id,
                "key_version": key_version,
            }
        previous = event_hash
    return {
        "valid": True,
        "checked": len(rows),
        "legacy": legacy,
        "first_invalid": None,
    }


def check_database() -> bool:
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except psycopg.Error:
        return False


def record_privacy_media(
    path: str,
    sha256: str,
    size_bytes: int,
    key_version: str | None,
    expires_at: datetime | None,
) -> None:
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO privacy_media
                (path, sha256, size_bytes, key_version, expires_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (path) DO UPDATE
            SET sha256 = EXCLUDED.sha256,
                size_bytes = EXCLUDED.size_bytes,
                key_version = EXCLUDED.key_version,
                expires_at = EXCLUDED.expires_at,
                deleted_at = NULL
            """,
            (path, sha256, size_bytes, key_version, expires_at),
        )
        connection.commit()


def get_chat_session(conversation_id: str) -> dict | None:
    try:
        with get_connection() as database_connection, database_connection.cursor() as cursor:
            try:
                cursor.execute(
                    """
                    SELECT conversation_id, active_supplier_name, active_supplier_gstin,
                           active_invoice_number, active_run_id, language, dialogue, updated_at
                    FROM chat_sessions
                    WHERE conversation_id = %s
                    """,
                    (conversation_id,),
                )
                row = cursor.fetchone()
                dialogue = row[6] if row else {}
                updated_at = row[7] if row else None
            except psycopg_errors.UndefinedColumn:
                # Migration 015 is pending; keep the pre-dialogue session memory.
                database_connection.rollback()
                cursor.execute(
                    """
                    SELECT conversation_id, active_supplier_name, active_supplier_gstin,
                           active_invoice_number, active_run_id, language, updated_at
                    FROM chat_sessions
                    WHERE conversation_id = %s
                    """,
                    (conversation_id,),
                )
                row = cursor.fetchone()
                dialogue = {}
                updated_at = row[6] if row else None
    except psycopg.Error:
        # Session memory is an enhancement, not a reason to take the chat down
        # when a local database is unavailable or the migration is pending.
        return None
    if row is None:
        return None
    return {
        "conversation_id": row[0],
        "active_supplier_name": row[1],
        "active_supplier_gstin": row[2],
        "active_invoice_number": row[3],
        "active_run_id": row[4],
        "language": row[5],
        "dialogue": dialogue or {},
        "updated_at": updated_at.isoformat(),
    }


def save_chat_session(conversation_id: str, context: dict) -> None:
    dialogue = context.get("dialogue") or {}
    values = (
        conversation_id,
        context.get("active_supplier_name"),
        context.get("active_supplier_gstin"),
        context.get("active_invoice_number"),
        context.get("active_run_id"),
        context.get("language") or "english",
    )
    try:
        with get_connection() as database_connection:
            with database_connection.cursor() as cursor:
                try:
                    cursor.execute(
                        """
                        INSERT INTO chat_sessions (
                            conversation_id, active_supplier_name, active_supplier_gstin,
                            active_invoice_number, active_run_id, language, dialogue
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (conversation_id) DO UPDATE SET
                            active_supplier_name = COALESCE(EXCLUDED.active_supplier_name, chat_sessions.active_supplier_name),
                            active_supplier_gstin = COALESCE(EXCLUDED.active_supplier_gstin, chat_sessions.active_supplier_gstin),
                            active_invoice_number = COALESCE(EXCLUDED.active_invoice_number, chat_sessions.active_invoice_number),
                            active_run_id = COALESCE(EXCLUDED.active_run_id, chat_sessions.active_run_id),
                            language = COALESCE(EXCLUDED.language, chat_sessions.language),
                            dialogue = chat_sessions.dialogue || EXCLUDED.dialogue,
                            updated_at = now()
                        """,
                        (*values, Json(dialogue)),
                    )
                except psycopg_errors.UndefinedColumn:
                    # Migration 015 is pending; persist focus fields without it.
                    database_connection.rollback()
                    cursor.execute(
                        """
                        INSERT INTO chat_sessions (
                            conversation_id, active_supplier_name, active_supplier_gstin,
                            active_invoice_number, active_run_id, language
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (conversation_id) DO UPDATE SET
                            active_supplier_name = COALESCE(EXCLUDED.active_supplier_name, chat_sessions.active_supplier_name),
                            active_supplier_gstin = COALESCE(EXCLUDED.active_supplier_gstin, chat_sessions.active_supplier_gstin),
                            active_invoice_number = COALESCE(EXCLUDED.active_invoice_number, chat_sessions.active_invoice_number),
                            active_run_id = COALESCE(EXCLUDED.active_run_id, chat_sessions.active_run_id),
                            language = COALESCE(EXCLUDED.language, chat_sessions.language),
                            updated_at = now()
                        """,
                        values,
                    )
            database_connection.commit()
    except psycopg.Error:
        return


def connection() -> Generator[psycopg.Connection]:
    with get_connection() as database_connection:
        yield database_connection


def save_whatsapp_contact(
    phone_number: str,
    party_name: str | None = None,
    gstin: str | None = None,
    email: str | None = None,
    language: str | None = None,
) -> None:
    email_encrypted = encrypt_text(email, "email", phone_number.encode("utf-8"))
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO whatsapp_contacts
                    (phone_number, party_name, gstin, email, language,
                     email_encrypted, email_key_version)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (phone_number) DO UPDATE
                SET party_name = EXCLUDED.party_name,
                    gstin = EXCLUDED.gstin,
                    email = CASE
                        WHEN EXCLUDED.email_encrypted IS NOT NULL THEN NULL
                        ELSE COALESCE(EXCLUDED.email, whatsapp_contacts.email)
                    END,
                    email_encrypted = COALESCE(
                        EXCLUDED.email_encrypted, whatsapp_contacts.email_encrypted
                    ),
                    email_key_version = COALESCE(
                        EXCLUDED.email_key_version, whatsapp_contacts.email_key_version
                    ),
                    language = COALESCE(EXCLUDED.language, whatsapp_contacts.language),
                    status = 'active'
                """,
                (
                    phone_number,
                    party_name,
                    gstin,
                    email if email_encrypted is None else None,
                    language,
                    email_encrypted,
                    get_settings().privacy_key_version if email_encrypted else None,
                ),
            )
        database_connection.commit()


def update_whatsapp_contact_language(phone_number: str, language: str) -> None:
    """Change a user's saved reply language without touching their profile."""
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                "UPDATE whatsapp_contacts SET language = %s WHERE phone_number = %s",
                (language, phone_number),
            )
        database_connection.commit()


def _contact_email(plain: str | None, encrypted: bytes | None, phone: str) -> str | None:
    if encrypted is not None:
        try:
            return decrypt_text(encrypted, "email", phone.encode("utf-8"))
        except Exception:  # noqa: BLE001 - a bad key must not break the contact list
            return None
    return plain


def get_whatsapp_contact(phone_number: str) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT phone_number, party_name, gstin, email, status, language,
                   email_encrypted
            FROM whatsapp_contacts
            WHERE phone_number = %s
            """,
            (phone_number,),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    return {
        "phone_number": row[0],
        "party_name": row[1],
        "gstin": row[2],
        "email": _contact_email(row[3], row[6], row[0]),
        "status": row[4],
        "language": row[5],
    }


def get_whatsapp_contacts() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT phone_number, party_name, gstin, email, status, language,
                   email_encrypted
            FROM whatsapp_contacts
            ORDER BY created_at DESC
            """
        )
        rows = cursor.fetchall()
    return [
        {
            "phone_number": row[0],
            "party_name": row[1],
            "gstin": row[2],
            "email": _contact_email(row[3], row[6], row[0]),
            "status": row[4],
            "language": row[5],
        }
        for row in rows
    ]


def get_whatsapp_onboarding(phone_number: str) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT phone_number, state, party_name, gstin, language
            FROM whatsapp_onboarding_sessions
            WHERE phone_number = %s
            """,
            (phone_number,),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    return {
        "phone_number": row[0],
        "state": row[1],
        "party_name": row[2],
        "gstin": row[3],
        "language": row[4],
    }


def save_whatsapp_onboarding(
    phone_number: str,
    state: str,
    party_name: str | None = None,
    gstin: str | None = None,
    language: str | None = None,
) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO whatsapp_onboarding_sessions
                    (phone_number, state, party_name, gstin, language)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (phone_number) DO UPDATE
                SET state = EXCLUDED.state,
                    party_name = EXCLUDED.party_name,
                    gstin = EXCLUDED.gstin,
                    language = COALESCE(EXCLUDED.language, whatsapp_onboarding_sessions.language),
                    updated_at = now()
                """,
                (phone_number, state, party_name, gstin, language),
            )
        database_connection.commit()


def delete_whatsapp_onboarding(phone_number: str) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM whatsapp_onboarding_sessions WHERE phone_number = %s",
                (phone_number,),
            )
        database_connection.commit()


def save_whatsapp_message(message: dict, route: str) -> None:
    text = message.get("text")
    raw_encrypted = encrypt_text(
        text, "message", str(message["message_id"]).encode("utf-8")
    )
    redacted_text = redact(text, "storage", use_sie=False) if text else text
    expires_at = datetime.now(UTC) + timedelta(
        days=get_settings().privacy_message_retention_days
    )
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO whatsapp_messages
                    (message_id, sender_id, message_type, media_id, filename,
                     message_text, route, raw_text_encrypted, text_key_version,
                     redacted_at, expires_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now(), %s)
                ON CONFLICT (message_id) DO NOTHING
                """,
                (
                    message["message_id"],
                    message["sender_id"],
                    message["message_type"],
                    message.get("media_id"),
                    message.get("filename"),
                    redacted_text,
                    route,
                    raw_encrypted,
                    get_settings().privacy_key_version if raw_encrypted else None,
                    expires_at,
                ),
            )
        database_connection.commit()


def update_whatsapp_message(
    message_id: str,
    status: str,
    run_id: str | None = None,
    error: str | None = None,
    response_text: str | None = None,
) -> None:
    raw_response = encrypt_text(
        response_text, "message", f"response:{message_id}".encode()
    )
    redacted_response = redact(response_text, "storage", use_sie=False) if response_text else None
    redacted_error = redact(error, "storage", use_sie=False) if error else error
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE whatsapp_messages
                SET processing_status = %s,
                    run_id = COALESCE(%s, run_id),
                    processing_error = %s,
                    response_text = COALESCE(%s, response_text),
                    response_text_encrypted = COALESCE(
                        %s, response_text_encrypted
                    )
                WHERE message_id = %s
                """,
                (
                    status,
                    run_id,
                    redacted_error,
                    redacted_response,
                    raw_response,
                    message_id,
                ),
            )
        database_connection.commit()


def get_whatsapp_messages(limit: int = 50) -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT message_id, sender_id, message_type, media_id, filename,
                   message_text, route, processing_status, processing_error,
                   run_id, received_at, response_text
            FROM whatsapp_messages
            ORDER BY received_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cursor.fetchall()
    return [
        {
            "message_id": row[0],
            "sender_id": row[1],
            "message_type": row[2],
            "media_id": row[3],
            "filename": row[4],
            "text": row[5],
            "route": row[6],
            "processing_status": row[7],
            "processing_error": row[8],
            "run_id": row[9],
            "received_at": row[10].isoformat(),
            "response_text": row[11],
        }
        for row in rows
    ]


def candidate_hash(candidate: dict) -> str:
    """Stable hash of an approval candidate; binds an approval to its data."""
    canonical = json.dumps(
        candidate, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def candidate_hmac_value(candidate: dict) -> str:
    return hmac_hex(candidate_hash(candidate), "approval-hmac")


def verify_candidate_hmac(candidate: dict, signature: str | None) -> bool:
    return verify_hmac(candidate_hash(candidate), signature, "approval-hmac")


def save_approval_run(
    run_id: str,
    candidate: dict,
    status: str = "needs_approval",
    rule_results: list[dict] | None = None,
    sender_id: str | None = None,
) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO approval_runs
                    (run_id, status, candidate, rule_results, sender_id,
                     candidate_hash, candidate_hmac, candidate_key_version)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    run_id,
                    status,
                    Json(candidate),
                    Json(rule_results or []),
                    sender_id,
                    candidate_hash(candidate),
                    candidate_hmac_value(candidate),
                    get_settings().privacy_key_version,
                ),
            )
        database_connection.commit()


def get_approval_run(run_id: str) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT run_id, status, candidate, rule_results, sender_id,
                       candidate_hash, candidate_hmac
                FROM approval_runs
                WHERE run_id = %s
                """,
                (run_id,),
            )
            row = cursor.fetchone()

    if row is None:
        return None

    return {
        "run_id": row[0],
        "status": row[1],
        "candidate": row[2],
        "rule_results": row[3] or [],
        "sender_id": row[4],
        "candidate_hash": row[5],
        "candidate_hmac": row[6],
    }


def mark_approval_run_posted(run_id: str) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE approval_runs
                SET status = 'posted', approved_at = now()
                WHERE run_id = %s AND status IN ('needs_approval', 'held')
                """,
                (run_id,),
            )
        database_connection.commit()


def mark_approval_run_rejected(run_id: str) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE approval_runs
                SET status = 'rejected', approved_at = now()
                WHERE run_id = %s AND status IN ('needs_approval', 'held')
                """,
                (run_id,),
            )
            if cursor.rowcount != 1:
                raise ValueError("Run is missing or is no longer pending")
            insert_audit_event(
                run_id,
                "invoice_rejected",
                {"reason": "operator_rejected"},
                cursor=cursor,
            )
        database_connection.commit()


def get_pending_approval_runs() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT run_id, status, candidate, rule_results, sender_id, created_at
                FROM approval_runs
                WHERE status IN ('needs_approval', 'held')
                ORDER BY created_at ASC
                """
            )
            rows = cursor.fetchall()

    return [
        {
            "run_id": row[0],
            "status": row[1],
            "candidate": row[2],
            "rule_results": row[3] or [],
            "sender_id": row[4],
            "created_at": row[5].isoformat(),
        }
        for row in rows
    ]


APPROVAL_RUN_STATUSES = {"needs_approval", "held", "posted", "rejected", "archived"}


def _approval_run_row(row) -> dict:
    return {
        "run_id": row[0],
        "status": row[1],
        "candidate": row[2],
        "rule_results": row[3] or [],
        "sender_id": row[4],
        "created_at": row[5].isoformat(),
        "approved_at": row[6].isoformat() if row[6] else None,
    }


def list_approval_runs(status: str | None = None, limit: int = 200) -> list[dict]:
    """Return approval runs of every status, newest first (read-only)."""
    query = """
        SELECT run_id, status, candidate, rule_results, sender_id,
               created_at, approved_at
        FROM approval_runs
    """
    parameters: list = []
    if status is not None:
        query += " WHERE status = %s"
        parameters.append(status)
    query += " ORDER BY created_at DESC LIMIT %s"
    parameters.append(limit)
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(query, parameters)
        rows = cursor.fetchall()
    return [_approval_run_row(row) for row in rows]


def get_approval_run_detail(run_id: str) -> dict | None:
    """Return one run with its ledger row and audit events (read-only)."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT run_id, status, candidate, rule_results, sender_id,
                   created_at, approved_at
            FROM approval_runs
            WHERE run_id = %s
            """,
            (run_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        cursor.execute(
            """
            SELECT id, invoice_number, total_amount, status, created_at
            FROM invoices
            WHERE external_ref = %s
            """,
            (run_id,),
        )
        invoice_row = cursor.fetchone()
        cursor.execute(
            """
            SELECT id, run_id, event_type, payload, created_at
            FROM audit_events
            WHERE run_id = %s
            ORDER BY created_at ASC, id ASC
            """,
            (run_id,),
        )
        event_rows = cursor.fetchall()

    detail = _approval_run_row(row)
    detail["ledger_entry"] = (
        {
            "invoice_id": invoice_row[0],
            "invoice_number": invoice_row[1],
            "total_amount": str(invoice_row[2]) if invoice_row[2] is not None else None,
            "status": invoice_row[3],
            "created_at": invoice_row[4].isoformat(),
        }
        if invoice_row
        else None
    )
    detail["audit_events"] = [_audit_event_row(event) for event in event_rows]
    return detail


def override_held_approval_run(run_id: str, reason: str) -> None:
    """Move a held run back to needs_approval and record who overrode which rules."""
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE approval_runs
                SET status = 'needs_approval'
                WHERE run_id = %s AND status = 'held'
                RETURNING rule_results
                """,
                (run_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise ValueError("Run is missing or is not held")
            overridden_rules = [
                rule.get("rule_name", "party_match")
                for rule in (row[0] or [])
                if rule.get("status") not in {"pass", "matched"}
            ]
            insert_audit_event(
                run_id,
                "invoice_hold_overridden",
                {
                    "actor": "dashboard_operator",
                    "reason": reason,
                    "overridden_rules": overridden_rules,
                },
                cursor=cursor,
            )
        database_connection.commit()


def list_posted_invoices(limit: int = 200) -> list[dict]:
    """Return ledger rows, newest first (read-only)."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, external_ref, invoice_number, invoice_date, total_amount,
                   status, raw_json, created_at
            FROM invoices
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cursor.fetchall()
    return [
        {
            "invoice_id": row[0],
            "run_id": row[1],
            "invoice_number": row[2],
            "invoice_date": row[3].isoformat() if row[3] else None,
            "total_amount": str(row[4]) if row[4] is not None else None,
            "status": row[5],
            "supplier_name": (row[6] or {}).get("supplier_name"),
            "supplier_gstin": (row[6] or {}).get("supplier_gstin"),
            "currency": (row[6] or {}).get("currency", "INR"),
            "created_at": row[7].isoformat(),
        }
        for row in rows
    ]


def list_payments(limit: int = 200) -> list[dict]:
    """Return recorded payments with their latest reminder, newest first (read-only)."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT p.id, p.transaction_date, p.utr, p.payer_name, p.amount,
                   p.narration, p.match_status, p.matched_invoice_number,
                   p.invoice_total, p.amount_due, p.match_reason, p.created_at,
                   r.id, r.status
            FROM payments p
            LEFT JOIN LATERAL (
                SELECT id, status
                FROM reminder_drafts
                WHERE payment_id = p.id
                ORDER BY created_at DESC
                LIMIT 1
            ) r ON TRUE
            ORDER BY p.created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cursor.fetchall()
    return [
        {
            "payment_id": row[0],
            "transaction_date": row[1].isoformat(),
            "utr": row[2],
            "payer_name": row[3],
            "amount": str(row[4]),
            "narration": row[5],
            "match_status": row[6],
            "matched_invoice_number": row[7],
            "invoice_total": str(row[8]) if row[8] is not None else None,
            "amount_due": str(row[9]) if row[9] is not None else None,
            "match_reason": row[10],
            "created_at": row[11].isoformat(),
            "reminder_id": row[12],
            "reminder_status": row[13],
        }
        for row in rows
    ]


def get_payment(payment_id: int) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, transaction_date, utr, payer_name, amount, narration,
                   match_status, matched_invoice_number, invoice_total,
                   amount_due, match_reason, created_at
            FROM payments
            WHERE id = %s
            """,
            (payment_id,),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    return {
        "payment_id": row[0],
        "transaction_date": row[1].isoformat(),
        "utr": row[2],
        "payer_name": row[3],
        "amount": str(row[4]),
        "narration": row[5],
        "match_status": row[6],
        "matched_invoice_number": row[7],
        "invoice_total": str(row[8]) if row[8] is not None else None,
        "amount_due": str(row[9]) if row[9] is not None else None,
        "match_reason": row[10],
        "created_at": row[11].isoformat(),
    }


def list_posted_invoices_between(start: date, end: date) -> list[dict]:
    """Posted invoices whose invoice date (or upload date) is in the window."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT i.id, i.external_ref, i.invoice_number,
                   COALESCE(i.invoice_date, i.created_at::date) AS effective_date,
                   i.total_amount, i.raw_json, i.created_at
            FROM invoices AS i
            WHERE i.status = 'posted'
              AND COALESCE(i.invoice_date, i.created_at::date) BETWEEN %s AND %s
            ORDER BY effective_date, i.id
            """,
            (start, end),
        )
        rows = cursor.fetchall()
    return [
        {
            "invoice_id": row[0],
            "run_id": row[1],
            "invoice_number": row[2],
            "invoice_date": row[3].isoformat() if row[3] else None,
            "total_amount": str(row[4]) if row[4] is not None else "0",
            "candidate": row[5] or {},
            "created_at": row[6].isoformat(),
        }
        for row in rows
    ]


def list_payments_between(start: date, end: date) -> list[dict]:
    """Payments in the window, with the matched invoice's supplier when known."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT p.id, p.transaction_date, p.payer_name, p.amount,
                   p.match_status, p.matched_invoice_number,
                   COALESCE(
                       i.raw_json->>'supplier_name',
                       i.raw_json->>'supplier'
                   ) AS matched_supplier
            FROM payments AS p
            LEFT JOIN LATERAL (
                SELECT raw_json
                FROM invoices
                WHERE invoice_number = p.matched_invoice_number
                  AND status = 'posted'
                ORDER BY created_at DESC
                LIMIT 1
            ) AS i ON TRUE
            WHERE p.transaction_date BETWEEN %s AND %s
            ORDER BY p.transaction_date, p.id
            """,
            (start, end),
        )
        rows = cursor.fetchall()
    return [
        {
            "payment_id": row[0],
            "transaction_date": row[1].isoformat(),
            "payer_name": row[2],
            "amount": str(row[3]),
            "match_status": row[4],
            "matched_invoice_number": row[5],
            "matched_supplier": row[6],
        }
        for row in rows
    ]


def get_open_invoices_as_of(as_of: date) -> list[dict]:
    """Posted invoices with their paid amount, as of a date."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT i.id, i.invoice_number,
                   COALESCE(i.invoice_date, i.created_at::date) AS effective_date,
                   COALESCE(i.total_amount, 0), i.raw_json,
                   COALESCE(SUM(p.amount) FILTER (
                       WHERE p.match_status IN ('matched', 'partial', 'overpaid')
                   ), 0) AS amount_paid
            FROM invoices AS i
            LEFT JOIN payments AS p
                ON p.matched_invoice_number = i.invoice_number
               AND p.transaction_date <= %s
            WHERE i.status = 'posted'
              AND i.invoice_number IS NOT NULL
              AND COALESCE(i.invoice_date, i.created_at::date) <= %s
            GROUP BY i.id, i.invoice_number, i.invoice_date, i.created_at,
                     i.total_amount, i.raw_json
            ORDER BY effective_date, i.id
            """,
            (as_of, as_of),
        )
        rows = cursor.fetchall()
    return [
        {
            "invoice_id": row[0],
            "invoice_number": row[1],
            "invoice_date": row[2].isoformat() if row[2] else None,
            "total_amount": str(row[3]) if row[3] is not None else "0",
            "candidate": row[4] or {},
            "amount_paid": str(row[5]) if row[5] is not None else "0",
        }
        for row in rows
    ]


def list_approval_runs_between(
    start: date,
    end: date,
    statuses: tuple[str, ...] = ("held", "needs_approval"),
) -> list[dict]:
    """Open approval runs created in the window, for per-vendor open items."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT run_id, status, candidate, created_at
            FROM approval_runs
            WHERE status = ANY(%s)
              AND created_at::date BETWEEN %s AND %s
            ORDER BY created_at, run_id
            """,
            (list(statuses), start, end),
        )
        rows = cursor.fetchall()
    return [
        {
            "run_id": row[0],
            "status": row[1],
            "candidate": row[2] or {},
            "created_at": row[3].isoformat(),
        }
        for row in rows
    ]


def _audit_event_row(row) -> dict:
    return {
        "id": row[0],
        "run_id": row[1],
        "event_type": row[2],
        "payload": row[3] or {},
        "created_at": row[4].isoformat(),
    }


def list_audit_events(limit: int = 300) -> list[dict]:
    """Return audit events, newest first (read-only)."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, run_id, event_type, payload, created_at
            FROM audit_events
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cursor.fetchall()
    return [_audit_event_row(row) for row in rows]


def archive_demo_approval_runs() -> int:
    """Archive seeded/demo invoice runs without deleting their audit history."""
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE approval_runs
                SET status = 'archived', approved_at = now()
                WHERE status IN ('needs_approval', 'held')
                  AND candidate->>'invoice_number' LIKE 'DEMO-%'
                RETURNING run_id
                """
            )
            run_ids = [row[0] for row in cursor.fetchall()]
            for run_id in run_ids:
                insert_audit_event(
                    run_id,
                    "invoice_archived",
                    {"reason": "demo_cleanup"},
                    cursor=cursor,
                )
        database_connection.commit()

    return len(run_ids)

def get_party_languages() -> dict[str, str]:
    """Preferred reply language per party name (read-only)."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute("SELECT name, language FROM parties")
        rows = cursor.fetchall()
    return {row[0]: row[1] for row in rows}


def get_party_names() -> list[str]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT name
                FROM parties
                ORDER BY name
                """
            )
            rows = cursor.fetchall()

    return [row[0] for row in rows]


def _vector_literal(vector) -> str:
    """pgvector text input, e.g. ``[0.1000000,0.2000000]``."""
    return "[" + ",".join(f"{float(value):.7f}" for value in vector) + "]"


def upsert_hsn_codes(rows: list[dict]) -> int:
    """Insert or refresh HSN codes with their embeddings."""
    if not rows:
        return 0
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            for row in rows:
                cursor.execute(
                    """
                    INSERT INTO hsn_codes
                        (code, description, chapter, embedding, embedding_model)
                    VALUES (%s, %s, %s, %s::vector, %s)
                    ON CONFLICT (code) DO UPDATE
                    SET description = EXCLUDED.description,
                        chapter = EXCLUDED.chapter,
                        embedding = EXCLUDED.embedding,
                        embedding_model = EXCLUDED.embedding_model,
                        updated_at = now()
                    """,
                    (
                        row["code"],
                        row["description"],
                        row.get("chapter"),
                        _vector_literal(row["embedding"]),
                        row["embedding_model"],
                    ),
                )
        database_connection.commit()
    return len(rows)


def search_hsn_codes(embedding, limit: int = 5) -> list[dict]:
    """Nearest HSN codes by cosine similarity."""
    if not embedding:
        return []
    literal = _vector_literal(embedding)
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT code, description, chapter,
                   1 - (embedding <=> %s::vector) AS score
            FROM hsn_codes
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (literal, literal, limit),
        )
        rows = cursor.fetchall()
    return [
        {
            "code": row[0],
            "description": row[1],
            "chapter": row[2],
            "score": float(row[3]),
        }
        for row in rows
    ]


def count_hsn_codes() -> int:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM hsn_codes")
        return int(cursor.fetchone()[0])


def upsert_party_embedding(
    party_name: str,
    embedding,
    embedding_model: str,
) -> None:
    """Insert or refresh a party name embedding."""
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO party_embeddings (party_name, embedding, embedding_model)
                VALUES (%s, %s::vector, %s)
                ON CONFLICT (party_name) DO UPDATE
                SET embedding = EXCLUDED.embedding,
                    embedding_model = EXCLUDED.embedding_model,
                    updated_at = now()
                """,
                (party_name, _vector_literal(embedding), embedding_model),
            )
        database_connection.commit()


def search_party_embeddings(embedding, limit: int = 5) -> list[dict]:
    """Nearest parties by name similarity."""
    if not embedding:
        return []
    literal = _vector_literal(embedding)
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT party_name, 1 - (embedding <=> %s::vector) AS score
            FROM party_embeddings
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (literal, literal, limit),
        )
        rows = cursor.fetchall()
    return [{"party_name": row[0], "score": float(row[1])} for row in rows]


def count_party_embeddings() -> int:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM party_embeddings")
        return int(cursor.fetchone()[0])


def list_tally_stock_items() -> list[dict]:
    """Return stock-item mappings (global and per supplier)."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, supplier_key, item_key, description, stock_item_name,
                   unit, godown, hsn_code
            FROM tally_stock_items
            ORDER BY supplier_key, item_key
            """
        )
        rows = cursor.fetchall()
    return [
        {
            "id": row[0],
            "supplier_key": row[1],
            "item_key": row[2],
            "description": row[3],
            "stock_item_name": row[4],
            "unit": row[5],
            "godown": row[6],
            "hsn_code": row[7],
        }
        for row in rows
    ]


def save_tally_stock_item(
    supplier_key: str,
    item_key: str,
    stock_item_name: str,
    unit: str = "Nos",
    godown: str = "Main Location",
    hsn_code: str | None = None,
    description: str | None = None,
) -> dict:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO tally_stock_items
                    (supplier_key, item_key, description, stock_item_name, unit, godown, hsn_code)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (supplier_key, item_key) DO UPDATE
                SET description = EXCLUDED.description,
                    stock_item_name = EXCLUDED.stock_item_name,
                    unit = EXCLUDED.unit,
                    godown = EXCLUDED.godown,
                    hsn_code = EXCLUDED.hsn_code
                RETURNING id
                """,
                (
                    supplier_key,
                    item_key,
                    description,
                    stock_item_name,
                    unit,
                    godown,
                    hsn_code,
                ),
            )
            row = cursor.fetchone()
        database_connection.commit()
    return {
        "id": row[0] if row else None,
        "supplier_key": supplier_key,
        "item_key": item_key,
        "description": description,
        "stock_item_name": stock_item_name,
        "unit": unit,
        "godown": godown,
        "hsn_code": hsn_code,
    }


def register_party_from_chat(
    name: str,
    gstin: str,
    language: str = "english",
    run_id: str | None = None,
) -> None:
    """Register a supplier after an explicit owner action in chat."""
    audit_run_id = run_id or "chat-vendor-registration"
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO parties (name, gstin, language)
                VALUES (%s, %s, %s)
                ON CONFLICT (name) DO UPDATE
                SET gstin = EXCLUDED.gstin,
                    language = EXCLUDED.language
                """,
                (name, gstin, language),
            )
            insert_audit_event(
                audit_run_id,
                "vendor_registered_from_chat",
                {"supplier_name": name, "gstin": gstin, "actor": "chat_operator"},
                cursor=cursor,
            )
        database_connection.commit()


def get_open_invoices() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    i.invoice_number,
                    i.total_amount,
                    i.raw_json,
                    COALESCE(SUM(p.amount), 0) AS amount_paid
                FROM invoices AS i
                LEFT JOIN payments AS p
                    ON p.matched_invoice_number = i.invoice_number
                   AND p.match_status IN ('matched', 'partial', 'overpaid')
                WHERE i.status IN ('candidate', 'posted')
                  AND i.invoice_number IS NOT NULL
                GROUP BY i.id, i.invoice_number, i.total_amount, i.raw_json
                HAVING COALESCE(SUM(p.amount), 0) < i.total_amount
                ORDER BY i.created_at DESC
                """
            )
            rows = cursor.fetchall()

    return [
        {
            "invoice_number": row[0],
            "total_amount": row[1],
            "supplier_name": (row[2] or {}).get("supplier_name", "Unknown"),
            "amount_paid": row[3],
        }
        for row in rows
    ]


def get_existing_invoice_keys() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT invoice_number, raw_json
                FROM invoices
                WHERE status IN ('candidate', 'posted')
                  AND invoice_number IS NOT NULL
                UNION ALL
                SELECT candidate->>'invoice_number', candidate
                FROM approval_runs
                WHERE status IN ('needs_approval', 'held')
                  AND candidate->>'invoice_number' IS NOT NULL
                """
            )
            rows = cursor.fetchall()

    return [
        {
            "invoice_number": row[0],
            "supplier_name": (row[1] or {}).get(
                "supplier_name",
                (row[1] or {}).get("supplier", ""),
            ),
        }
        for row in rows
    ]


def save_payment_match(payment, match) -> int:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO payments (
                    transaction_date, utr, payer_name, amount, narration,
                    match_status, matched_invoice_number, invoice_total,
                    amount_due, match_reason
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (utr) DO UPDATE SET
                    transaction_date = EXCLUDED.transaction_date,
                    payer_name = EXCLUDED.payer_name,
                    amount = EXCLUDED.amount,
                    narration = EXCLUDED.narration,
                    match_status = EXCLUDED.match_status,
                    matched_invoice_number = EXCLUDED.matched_invoice_number,
                    invoice_total = EXCLUDED.invoice_total,
                    amount_due = EXCLUDED.amount_due,
                    match_reason = EXCLUDED.match_reason
                RETURNING id
                """,
                (
                    payment.transaction_date,
                    payment.utr,
                    payment.payer_name,
                    payment.amount,
                    payment.narration,
                    match.status,
                    match.invoice_number,
                    match.invoice_total,
                    match.amount_due,
                    match.reason,
                ),
            )
            payment_id = cursor.fetchone()[0]
        database_connection.commit()

    return payment_id


def save_reminder_draft(
    payment_id: int,
    invoice_number: str,
    message: str,
    payer_name: str | None = None,
    amount_received=None,
    amount_due=None,
    invoice_total=None,
) -> int:
    """Draft (or refresh) the reminder for a partial payment.

    Any other reminder still waiting for approval on the same invoice is
    superseded first, so only one pending reminder exists per invoice.
    """
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE reminder_drafts
                SET status = 'superseded', decided_at = now()
                WHERE UPPER(invoice_number) = UPPER(%s)
                  AND status = 'needs_approval'
                  AND payment_id IS DISTINCT FROM %s
                """,
                (invoice_number, payment_id),
            )
            cursor.execute(
                """
                INSERT INTO reminder_drafts (
                    payment_id, invoice_number, message, reminder_type,
                    payer_name, amount_received, amount_due, invoice_total
                )
                VALUES (%s, %s, %s, 'partial_payment', %s, %s, %s, %s)
                ON CONFLICT (payment_id) DO UPDATE SET
                    invoice_number = EXCLUDED.invoice_number,
                    message = EXCLUDED.message,
                    payer_name = EXCLUDED.payer_name,
                    amount_received = EXCLUDED.amount_received,
                    amount_due = EXCLUDED.amount_due,
                    invoice_total = EXCLUDED.invoice_total
                RETURNING id
                """,
                (payment_id, invoice_number, message, payer_name, amount_received, amount_due, invoice_total),
            )
            reminder_id = cursor.fetchone()[0]
        database_connection.commit()

    return reminder_id


_REMINDER_COLUMNS = """
    r.id, r.payment_id, r.invoice_number, r.message, r.status, r.created_at,
    COALESCE(r.payer_name, p.payer_name), COALESCE(r.amount_received, p.amount, 0),
    COALESCE(r.amount_due, p.amount_due), COALESCE(r.invoice_total, p.invoice_total),
    p.utr, r.reminder_type, r.run_id, r.language, r.recipient, r.delivery_channel,
    r.delivery_status, r.sent_at, r.decided_at
"""


def _reminder_row(row) -> dict:
    return {
        "reminder_id": row[0],
        "id": row[0],
        "payment_id": row[1],
        "invoice_number": row[2],
        "message": row[3],
        "status": row[4],
        "created_at": row[5].isoformat(),
        "next_action": f"/reminders/{row[0]}/approve",
        "payer_name": row[6],
        "amount_received": str(row[7]) if row[7] is not None else "0.00",
        "amount_due": str(row[8]) if row[8] is not None else None,
        "invoice_total": str(row[9]) if row[9] is not None else None,
        "utr": row[10],
        "reminder_type": row[11],
        "run_id": row[12],
        "language": row[13],
        "recipient": row[14],
        "delivery_channel": row[15],
        "delivery_status": row[16],
        "sent_at": row[17].isoformat() if row[17] else None,
        "decided_at": row[18].isoformat() if row[18] else None,
    }


def get_reminder_draft(reminder_id: int) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT {_REMINDER_COLUMNS}
            FROM reminder_drafts r
            LEFT JOIN payments p ON p.id = r.payment_id
            WHERE r.id = %s
            """,
            (reminder_id,),
        )
        row = cursor.fetchone()
    return _reminder_row(row) if row else None


def get_pending_reminder_drafts() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT {_REMINDER_COLUMNS}
            FROM reminder_drafts r
            LEFT JOIN payments p ON p.id = r.payment_id
            WHERE r.status = 'needs_approval'
            ORDER BY r.created_at ASC
            """
        )
        rows = cursor.fetchall()
    return [_reminder_row(row) for row in rows]


def get_reminders_for_invoice(invoice_number: str, limit: int = 20) -> list[dict]:
    """Every reminder for an invoice, newest first (read-only)."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT {_REMINDER_COLUMNS}
            FROM reminder_drafts r
            LEFT JOIN payments p ON p.id = r.payment_id
            WHERE UPPER(r.invoice_number) = UPPER(%s)
            ORDER BY r.created_at DESC
            LIMIT %s
            """,
            (invoice_number, limit),
        )
        rows = cursor.fetchall()
    return [_reminder_row(row) for row in rows]


def get_invoice_collection_rows(invoice_number: str) -> list[dict]:
    """Posted ledger invoices with this number and the payments received against them."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT i.id, i.external_ref, i.invoice_number, i.total_amount,
                   COALESCE(i.raw_json->>'supplier_name', i.raw_json->>'supplier'),
                   COALESCE((
                       SELECT SUM(p.amount)
                       FROM payments p
                       WHERE UPPER(p.matched_invoice_number) = UPPER(i.invoice_number)
                         AND p.match_status IN ('matched', 'partial', 'overpaid')
                   ), 0)
            FROM invoices i
            WHERE UPPER(i.invoice_number) = UPPER(%s) AND i.status = 'posted'
            ORDER BY i.created_at DESC
            """,
            (invoice_number,),
        )
        rows = cursor.fetchall()
    return [
        {
            "invoice_id": row[0],
            "run_id": row[1],
            "invoice_number": row[2],
            "total_amount": row[3],
            "supplier_name": row[4],
            "amount_received": row[5],
        }
        for row in rows
    ]


class PendingReminderExists(Exception):
    """Another reminder for the invoice is already waiting for approval."""


def create_collection_reminder(
    run_id: str | None,
    invoice_number: str,
    payer_name: str,
    message: str,
    invoice_total,
    amount_received,
    amount_due,
    language: str,
    recipient: str | None,
) -> int:
    """Draft a collection reminder and audit it in one transaction.

    The partial unique index allows one pending reminder per invoice; a
    concurrent duplicate raises PendingReminderExists.
    """
    try:
        with get_connection() as database_connection:
            with database_connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO reminder_drafts (
                        payment_id, invoice_number, message, reminder_type, run_id, payer_name,
                        invoice_total, amount_received, amount_due, language, recipient
                    )
                    VALUES (NULL, %s, %s, 'collection', %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (invoice_number, message, run_id, payer_name, invoice_total, amount_received, amount_due, language, recipient),
                )
                reminder_id = cursor.fetchone()[0]
                insert_audit_event(
                    f"reminder-{reminder_id}",
                    "reminder_drafted",
                    {
                        "actor": "ledgerflow_agent",
                        "reminder_id": reminder_id,
                        "invoice_number": invoice_number,
                        "invoice_run_id": run_id,
                        "payer_name": payer_name,
                        "amount_due": str(amount_due),
                        "amount_received": str(amount_received),
                    },
                    cursor=cursor,
                )
            database_connection.commit()
    except psycopg.errors.UniqueViolation as error:
        raise PendingReminderExists(invoice_number) from error
    return reminder_id


def record_reminder_delivery(
    reminder_id: int,
    channel: str,
    delivered: bool,
    recipient: str | None,
    provider_message_id: str | None = None,
    error: str | None = None,
    delivery_state: str | None = None,
) -> None:
    """Store the outcome of sending an approved reminder, with its audit event."""
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE reminder_drafts
                SET status = %s, delivery_channel = %s, delivery_status = %s,
                    recipient = COALESCE(%s, recipient), provider_message_id = %s,
                    sent_at = CASE WHEN %s THEN now() ELSE sent_at END
                WHERE id = %s AND status = 'approved'
                """,
                (
                    delivery_state or ("sent" if delivered else "delivery_failed"),
                    channel,
                    "delivered" if delivered else "failed",
                    recipient,
                    provider_message_id,
                    delivered,
                    reminder_id,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("Reminder is not approved, or its delivery was already recorded.")
            insert_audit_event(
                f"reminder-{reminder_id}",
                "reminder_sent" if delivered else "reminder_delivery_failed",
                {
                    "actor": "ledgerflow_agent",
                    "reminder_id": reminder_id,
                    "channel": channel,
                    "recipient": recipient,
                    "provider_message_id": provider_message_id,
                    "error": error,
                },
                cursor=cursor,
            )
        database_connection.commit()


def mark_reminder_decided(reminder_id: int, status: str) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE reminder_drafts
                SET status = %s, decided_at = now()
                WHERE id = %s AND status = 'needs_approval'
                """,
                (status, reminder_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Reminder is missing or is no longer pending")
            insert_audit_event(
                f"reminder-{reminder_id}",
                f"reminder_{status}",
                {"reminder_id": reminder_id, "actor": "dashboard_operator"},
                cursor=cursor,
            )
        database_connection.commit()

# --- TallyPrime Export ------------------------------------------------------

TALLY_SETTING_FIELDS = (
    "company_name",
    "company_gstin",
    "voucher_type",
    "purchase_ledger",
    "cgst_ledger",
    "sgst_ledger",
    "igst_ledger",
    "round_off_ledger",
    "bank_ledger",
    "discount_ledger",
    "freight_ledger",
    "other_charges_ledger",
    "cess_ledger",
)


def get_tally_settings() -> dict:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {', '.join(TALLY_SETTING_FIELDS)}, updated_at FROM tally_settings WHERE id = 1"
        )
        row = cursor.fetchone()
    if row is None:
        return {name: None for name in TALLY_SETTING_FIELDS} | {"updated_at": None}
    settings = dict(zip(TALLY_SETTING_FIELDS, row[:-1]))
    settings["updated_at"] = row[-1].isoformat() if row[-1] else None
    return settings


def _upsert_tally_settings(cursor, values: dict, actor: str, extra: dict | None = None) -> None:
    cleaned = {name: (str(values.get(name)).strip() or None) if values.get(name) is not None else None for name in TALLY_SETTING_FIELDS}
    columns = ", ".join(TALLY_SETTING_FIELDS)
    placeholders = ", ".join(["%s"] * len(TALLY_SETTING_FIELDS))
    updates = ", ".join(f"{name} = EXCLUDED.{name}" for name in TALLY_SETTING_FIELDS)
    cursor.execute(
        f"""
        INSERT INTO tally_settings (id, {columns}) VALUES (1, {placeholders})
        ON CONFLICT (id) DO UPDATE SET {updates}, updated_at = now()
        """,
        [cleaned[name] for name in TALLY_SETTING_FIELDS],
    )
    payload = {"actor": actor, "fields": [name for name, value in cleaned.items() if value]} | (extra or {})
    insert_audit_event(
        "tally-settings",
        "tally_settings_updated",
        payload,
        cursor=cursor,
    )


def save_tally_settings(values: dict, actor: str = "dashboard_operator") -> dict:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            _upsert_tally_settings(cursor, values, actor)
        database_connection.commit()
    return get_tally_settings()


def save_tally_setup(values: dict, suppliers: list[dict], actor: str, conversation_id: str) -> dict:
    """Save a confirmed chat setup: company mapping and supplier ledgers in one transaction.

    Supplier rows keep any purchase-ledger override set in the dashboard.
    """
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            for supplier in suppliers:
                cursor.execute(
                    """
                    INSERT INTO tally_supplier_ledgers (supplier_key, supplier_name, supplier_ledger)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (supplier_key) DO UPDATE SET
                        supplier_name = EXCLUDED.supplier_name,
                        supplier_ledger = EXCLUDED.supplier_ledger,
                        updated_at = now()
                    """,
                    (supplier["supplier_key"], supplier["supplier_name"], supplier["supplier_ledger"]),
                )
            _upsert_tally_settings(
                cursor,
                values,
                actor,
                {"channel": "chat", "conversation_id": conversation_id, "suppliers": [item["supplier_name"] for item in suppliers]},
            )
            cursor.execute("DELETE FROM tally_setup_sessions WHERE conversation_id = %s", (conversation_id,))
        database_connection.commit()
    return get_tally_settings()


TALLY_SETUP_TIMEOUT_MINUTES = 30


def get_tally_setup_session(conversation_id: str) -> dict | None:
    """The in-progress chat setup, or None if there is none or it went idle for 30 minutes."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT state FROM tally_setup_sessions
            WHERE conversation_id = %s AND updated_at > now() - make_interval(mins => %s)
            """,
            (conversation_id, TALLY_SETUP_TIMEOUT_MINUTES),
        )
        row = cursor.fetchone()
    return row[0] if row else None


def save_tally_setup_session(conversation_id: str, state: dict) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO tally_setup_sessions (conversation_id, state) VALUES (%s, %s)
                ON CONFLICT (conversation_id) DO UPDATE SET state = EXCLUDED.state, updated_at = now()
                """,
                (conversation_id, Json(state)),
            )
        database_connection.commit()


def delete_tally_setup_session(conversation_id: str) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute("DELETE FROM tally_setup_sessions WHERE conversation_id = %s", (conversation_id,))
        database_connection.commit()


def list_tally_supplier_ledgers() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            "SELECT supplier_key, supplier_name, supplier_ledger, purchase_ledger, updated_at FROM tally_supplier_ledgers ORDER BY supplier_name"
        )
        rows = cursor.fetchall()
    return [
        {"supplier_key": row[0], "supplier_name": row[1], "supplier_ledger": row[2], "purchase_ledger": row[3], "updated_at": row[4].isoformat()}
        for row in rows
    ]


def get_tally_supplier_ledger(supplier_key: str) -> dict | None:
    return next((item for item in list_tally_supplier_ledgers() if item["supplier_key"] == supplier_key), None)


def save_tally_supplier_ledger(supplier_key: str, supplier_name: str, supplier_ledger: str, purchase_ledger: str | None) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO tally_supplier_ledgers (supplier_key, supplier_name, supplier_ledger, purchase_ledger)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (supplier_key) DO UPDATE SET
                    supplier_name = EXCLUDED.supplier_name,
                    supplier_ledger = EXCLUDED.supplier_ledger,
                    purchase_ledger = EXCLUDED.purchase_ledger,
                    updated_at = now()
                """,
                (supplier_key, supplier_name, supplier_ledger, purchase_ledger),
            )
        database_connection.commit()


def _tally_export_row(row, include_content: bool = False) -> dict:
    record = {
        "export_id": row[0],
        "run_id": row[1],
        "invoice_number": row[2],
        "format": row[3],
        "file_name": row[4],
        "mime_type": row[5],
        "size_bytes": row[6],
        "sha256": row[7],
        "summary": row[8] or {},
        "created_by": row[9],
        "created_at": row[10].isoformat(),
        "source_type": row[11],
        "source_id": row[12],
        "content_hmac": row[13],
        "key_version": row[14],
        "download_url": f"/tally-exports/{row[0]}/download",
    }
    if include_content:
        record["content"] = row[15]
    return record


_TALLY_EXPORT_COLUMNS = (
    "id, run_id, invoice_number, format, file_name, mime_type, size_bytes, sha256, "
    "summary, created_by, created_at, source_type, source_id, content_hmac, key_version"
)


def create_tally_export(
    run_id: str | None,
    export,
    source_type: str = "invoice",
    source_id: str = "",
) -> dict:
    """Store a generated file and its audit event in one transaction."""
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO tally_exports
                    (run_id, invoice_number, format, file_name, mime_type, content,
                     size_bytes, sha256, summary, source_type, source_id,
                     content_hmac, key_version)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING {_TALLY_EXPORT_COLUMNS}
                """,
                (
                    run_id,
                    export.summary["invoice_number"],
                    export.format,
                    export.file_name,
                    export.mime_type,
                    export.content,
                    export.size_bytes,
                    export.sha256,
                    Json(export.summary),
                    source_type,
                    source_id,
                    hmac_hex(export.content, "export-hmac"),
                    get_settings().privacy_key_version,
                ),
            )
            row = cursor.fetchone()
            insert_audit_event(
                run_id or f"{source_type}-{source_id}",
                "tally_export_created",
                {
                    "actor": "dashboard_operator",
                    "export_id": row[0],
                    "format": export.format,
                    "file_name": export.file_name,
                    "sha256": export.sha256,
                    "source_type": source_type,
                    "source_id": source_id,
                    "defaults_used": export.summary.get("defaults_used", []),
                },
                cursor=cursor,
            )
        database_connection.commit()
    return _tally_export_row(row)


def list_tally_exports_by_source(
    source_type: str, source_id: str, limit: int = 50
) -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT {_TALLY_EXPORT_COLUMNS}
            FROM tally_exports
            WHERE source_type = %s AND source_id = %s
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (source_type, source_id, limit),
        )
        rows = cursor.fetchall()
    return [_tally_export_row(row) for row in rows]


def get_tally_export(export_id: int, include_content: bool = False) -> dict | None:
    columns = _TALLY_EXPORT_COLUMNS + (", content" if include_content else "")
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(f"SELECT {columns} FROM tally_exports WHERE id = %s", (export_id,))
        row = cursor.fetchone()
    return _tally_export_row(row, include_content) if row else None


def list_tally_exports(run_id: str | None = None, limit: int = 100) -> list[dict]:
    query = f"SELECT {_TALLY_EXPORT_COLUMNS} FROM tally_exports"
    parameters: list = []
    if run_id is not None:
        query += " WHERE run_id = %s"
        parameters.append(run_id)
    query += " ORDER BY created_at DESC LIMIT %s"
    parameters.append(limit)
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(query, parameters)
        rows = cursor.fetchall()
    return [_tally_export_row(row) for row in rows]


def _tally_batch_row(row, include_content: bool = False) -> dict:
    record = {
        "batch_export_id": row[0],
        "format": row[1],
        "file_name": row[2],
        "mime_type": row[3],
        "size_bytes": row[4],
        "sha256": row[5],
        "run_ids": row[6] or [],
        "summary": row[7] or {},
        "created_at": row[8].isoformat(),
        "content_hmac": row[9],
        "key_version": row[10],
        "download_url": f"/tally-exports/batch/{row[0]}/download",
    }
    if include_content:
        record["content"] = row[11]
    return record


_TALLY_BATCH_COLUMNS = (
    "id, format, file_name, mime_type, size_bytes, sha256, run_ids, summary, "
    "created_at, content_hmac, key_version"
)


def create_tally_batch_export(generated, skipped: list[dict] | None = None) -> dict:
    """Store one multi-voucher import file and its audit event."""
    summary = {**generated.summary, "skipped": skipped or []}
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO tally_batch_exports
                    (format, file_name, mime_type, content, size_bytes, sha256,
                     run_ids, summary, content_hmac, key_version)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING {_TALLY_BATCH_COLUMNS}
                """,
                (
                    generated.format,
                    generated.file_name,
                    generated.mime_type,
                    generated.content,
                    generated.size_bytes,
                    generated.sha256,
                    Json(generated.run_ids),
                    Json(summary),
                    hmac_hex(generated.content, "export-hmac"),
                    get_settings().privacy_key_version,
                ),
            )
            row = cursor.fetchone()
            insert_audit_event(
                f"batch-{row[0]}",
                "tally_batch_export_created",
                {
                    "actor": "dashboard_operator",
                    "batch_export_id": row[0],
                    "file_name": generated.file_name,
                    "sha256": generated.sha256,
                    "vouchers": generated.summary.get("vouchers"),
                    "run_ids": generated.run_ids,
                },
                cursor=cursor,
            )
        database_connection.commit()
    return _tally_batch_row(row)


def get_tally_batch_export(export_id: int, include_content: bool = False) -> dict | None:
    columns = _TALLY_BATCH_COLUMNS + (", content" if include_content else "")
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {columns} FROM tally_batch_exports WHERE id = %s", (export_id,)
        )
        row = cursor.fetchone()
    return _tally_batch_row(row, include_content) if row else None


def list_tally_batch_exports(limit: int = 100) -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {_TALLY_BATCH_COLUMNS} FROM tally_batch_exports ORDER BY created_at DESC LIMIT %s",
            (limit,),
        )
        rows = cursor.fetchall()
    return [_tally_batch_row(row) for row in rows]


def batch_exports_for_run(run_id: str) -> list[dict]:
    """Batch files that already contain this run's voucher."""
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, file_name, created_at
            FROM tally_batch_exports
            WHERE run_ids @> %s
            ORDER BY created_at DESC
            """,
            (Json([run_id]),),
        )
        rows = cursor.fetchall()
    return [
        {
            "batch_export_id": row[0],
            "file_name": row[1],
            "created_at": row[2].isoformat(),
        }
        for row in rows
    ]
