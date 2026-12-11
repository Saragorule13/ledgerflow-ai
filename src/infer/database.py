from collections.abc import Generator

import psycopg
from psycopg.types.json import Json

from infer.config import get_settings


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


def check_database() -> bool:
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except psycopg.Error:
        return False


def get_chat_session(conversation_id: str) -> dict | None:
    try:
        with get_connection() as database_connection, database_connection.cursor() as cursor:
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
        "updated_at": row[6].isoformat(),
    }


def save_chat_session(conversation_id: str, context: dict) -> None:
    try:
        with get_connection() as database_connection:
            with database_connection.cursor() as cursor:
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
                    (
                        conversation_id,
                        context.get("active_supplier_name"),
                        context.get("active_supplier_gstin"),
                        context.get("active_invoice_number"),
                        context.get("active_run_id"),
                        context.get("language") or "english",
                    ),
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
) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO whatsapp_contacts (phone_number, party_name, gstin, email)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (phone_number) DO UPDATE
                SET party_name = EXCLUDED.party_name,
                    gstin = EXCLUDED.gstin,
                    email = COALESCE(EXCLUDED.email, whatsapp_contacts.email),
                    status = 'active'
                """,
                (phone_number, party_name, gstin, email),
            )
        database_connection.commit()


def get_whatsapp_contact(phone_number: str) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT phone_number, party_name, gstin, email, status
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
        "email": row[3],
        "status": row[4],
    }


def get_whatsapp_contacts() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT phone_number, party_name, gstin, email, status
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
            "email": row[3],
            "status": row[4],
        }
        for row in rows
    ]


def get_whatsapp_onboarding(phone_number: str) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT phone_number, state, party_name, gstin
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
    }


def save_whatsapp_onboarding(
    phone_number: str,
    state: str,
    party_name: str | None = None,
    gstin: str | None = None,
) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO whatsapp_onboarding_sessions
                    (phone_number, state, party_name, gstin)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (phone_number) DO UPDATE
                SET state = EXCLUDED.state,
                    party_name = EXCLUDED.party_name,
                    gstin = EXCLUDED.gstin,
                    updated_at = now()
                """,
                (phone_number, state, party_name, gstin),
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
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO whatsapp_messages
                    (message_id, sender_id, message_type, media_id, filename,
                     message_text, route)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (message_id) DO NOTHING
                """,
                (
                    message["message_id"],
                    message["sender_id"],
                    message["message_type"],
                    message.get("media_id"),
                    message.get("filename"),
                    message.get("text"),
                    route,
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
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE whatsapp_messages
                SET processing_status = %s,
                    run_id = COALESCE(%s, run_id),
                    processing_error = %s,
                    response_text = COALESCE(%s, response_text)
                WHERE message_id = %s
                """,
                (status, run_id, error, response_text, message_id),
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
                INSERT INTO approval_runs (run_id, status, candidate, rule_results, sender_id)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (run_id, status, Json(candidate), Json(rule_results or []), sender_id),
            )
        database_connection.commit()


def get_approval_run(run_id: str) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT run_id, status, candidate, rule_results, sender_id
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
            cursor.execute(
                """
                INSERT INTO audit_events (run_id, event_type, payload)
                VALUES (%s, %s, %s)
                """,
                (run_id, "invoice_rejected", Json({"reason": "operator_rejected"})),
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
            cursor.execute(
                """
                INSERT INTO audit_events (run_id, event_type, payload)
                VALUES (%s, %s, %s)
                """,
                (
                    run_id,
                    "invoice_hold_overridden",
                    Json(
                        {
                            "actor": "dashboard_operator",
                            "reason": reason,
                            "overridden_rules": overridden_rules,
                        }
                    ),
                ),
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
                cursor.execute(
                    """
                    INSERT INTO audit_events (run_id, event_type, payload)
                    VALUES (%s, %s, %s)
                    """,
                    (run_id, "invoice_archived", Json({"reason": "demo_cleanup"})),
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
            cursor.execute(
                """
                INSERT INTO audit_events (run_id, event_type, payload)
                VALUES (%s, %s, %s)
                """,
                (
                    audit_run_id,
                    "vendor_registered_from_chat",
                    Json({"supplier_name": name, "gstin": gstin, "actor": "chat_operator"}),
                ),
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
                cursor.execute(
                    "INSERT INTO audit_events (run_id, event_type, payload) VALUES (%s, %s, %s)",
                    (
                        f"reminder-{reminder_id}",
                        "reminder_drafted",
                        Json(
                            {
                                "actor": "ledgerflow_agent",
                                "reminder_id": reminder_id,
                                "invoice_number": invoice_number,
                                "invoice_run_id": run_id,
                                "payer_name": payer_name,
                                "amount_due": str(amount_due),
                                "amount_received": str(amount_received),
                            }
                        ),
                    ),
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
            cursor.execute(
                "INSERT INTO audit_events (run_id, event_type, payload) VALUES (%s, %s, %s)",
                (
                    f"reminder-{reminder_id}",
                    "reminder_sent" if delivered else "reminder_delivery_failed",
                    Json(
                        {
                            "actor": "ledgerflow_agent",
                            "reminder_id": reminder_id,
                            "channel": channel,
                            "recipient": recipient,
                            "provider_message_id": provider_message_id,
                            "error": error,
                        }
                    ),
                ),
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
            cursor.execute(
                """
                INSERT INTO audit_events (run_id, event_type, payload)
                VALUES (%s, %s, %s)
                """,
                (
                    f"reminder-{reminder_id}",
                    f"reminder_{status}",
                    Json({"reminder_id": reminder_id, "actor": "dashboard_operator"}),
                ),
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
    cursor.execute(
        "INSERT INTO audit_events (run_id, event_type, payload) VALUES (%s, %s, %s)",
        ("tally-settings", "tally_settings_updated", Json(payload)),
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
        "download_url": f"/tally-exports/{row[0]}/download",
    }
    if include_content:
        record["content"] = row[11]
    return record


_TALLY_EXPORT_COLUMNS = "id, run_id, invoice_number, format, file_name, mime_type, size_bytes, sha256, summary, created_by, created_at"


def create_tally_export(run_id: str, export) -> dict:
    """Store a generated file and its audit event in one transaction."""
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO tally_exports (run_id, invoice_number, format, file_name, mime_type, content, size_bytes, sha256, summary)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                ),
            )
            row = cursor.fetchone()
            cursor.execute(
                "INSERT INTO audit_events (run_id, event_type, payload) VALUES (%s, %s, %s)",
                (
                    run_id,
                    "tally_export_created",
                    Json(
                        {
                            "actor": "dashboard_operator",
                            "export_id": row[0],
                            "format": export.format,
                            "file_name": export.file_name,
                            "sha256": export.sha256,
                            "defaults_used": export.summary.get("defaults_used", []),
                        }
                    ),
                ),
            )
        database_connection.commit()
    return _tally_export_row(row)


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
