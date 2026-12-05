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


def connection() -> Generator[psycopg.Connection]:
    with get_connection() as database_connection:
        yield database_connection


def save_whatsapp_contact(
    phone_number: str,
    party_name: str | None = None,
    gstin: str | None = None,
) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO whatsapp_contacts (phone_number, party_name, gstin)
                VALUES (%s, %s, %s)
                ON CONFLICT (phone_number) DO UPDATE
                SET party_name = EXCLUDED.party_name,
                    gstin = EXCLUDED.gstin,
                    status = 'active'
                """,
                (phone_number, party_name, gstin),
            )
        database_connection.commit()


def get_whatsapp_contact(phone_number: str) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT phone_number, party_name, gstin, status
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
        "status": row[3],
    }


def get_whatsapp_contacts() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT phone_number, party_name, gstin, status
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
            "status": row[3],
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


def save_reminder_draft(payment_id: int, invoice_number: str, message: str) -> int:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO reminder_drafts (payment_id, invoice_number, message)
                VALUES (%s, %s, %s)
                ON CONFLICT (payment_id) DO UPDATE SET
                    invoice_number = EXCLUDED.invoice_number,
                    message = EXCLUDED.message
                RETURNING id
                """,
                (payment_id, invoice_number, message),
            )
            reminder_id = cursor.fetchone()[0]
        database_connection.commit()

    return reminder_id


def get_reminder_draft(reminder_id: int) -> dict | None:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, payment_id, invoice_number, message, status
                FROM reminder_drafts
                WHERE id = %s
                """,
                (reminder_id,),
            )
            row = cursor.fetchone()

    if row is None:
        return None

    return {
        "id": row[0],
        "payment_id": row[1],
        "invoice_number": row[2],
        "message": row[3],
        "status": row[4],
    }


def get_pending_reminder_drafts() -> list[dict]:
    with get_connection() as database_connection, database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT r.id, r.payment_id, r.invoice_number, r.message, r.status,
                       r.created_at, p.payer_name, p.amount, p.amount_due,
                       p.invoice_total, p.utr
                FROM reminder_drafts r
                JOIN payments p ON p.id = r.payment_id
                WHERE r.status = 'needs_approval'
                ORDER BY r.created_at ASC
                """
            )
            rows = cursor.fetchall()

    return [
        {
            "reminder_id": row[0],
            "payment_id": row[1],
            "invoice_number": row[2],
            "message": row[3],
            "status": row[4],
            "created_at": row[5].isoformat(),
            "next_action": f"/reminders/{row[0]}/approve",
            "payer_name": row[6],
            "amount_received": str(row[7]),
            "amount_due": str(row[8]) if row[8] is not None else None,
            "invoice_total": str(row[9]) if row[9] is not None else None,
            "utr": row[10],
        }
        for row in rows
    ]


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
