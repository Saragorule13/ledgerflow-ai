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
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                return cursor.fetchone() == (1,)
    except psycopg.Error:
        return False


def connection() -> Generator[psycopg.Connection, None, None]:
    with get_connection() as database_connection:
        yield database_connection


def save_approval_run(run_id: str, candidate: dict, status: str = "needs_approval") -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO approval_runs (run_id, status, candidate)
                VALUES (%s, %s, %s)
                """,
                (run_id, status, Json(candidate)),
            )
        database_connection.commit()


def get_approval_run(run_id: str) -> dict | None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT run_id, status, candidate
                FROM approval_runs
                WHERE run_id = %s
                """,
                (run_id,),
            )
            row = cursor.fetchone()

    if row is None:
        return None

    return {"run_id": row[0], "status": row[1], "candidate": row[2]}


def mark_approval_run_posted(run_id: str) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE approval_runs
                SET status = 'posted', approved_at = now()
                WHERE run_id = %s AND status = 'needs_approval'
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
                WHERE run_id = %s AND status = 'needs_approval'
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
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT run_id, status, candidate, created_at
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
            "created_at": row[3].isoformat(),
        }
        for row in rows
    ]

def get_party_names() -> list[str]:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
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
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT DISTINCT ON (invoice_number)
                    invoice_number, total_amount, raw_json
                FROM invoices
                WHERE status IN ('candidate', 'posted')
                  AND invoice_number IS NOT NULL
                ORDER BY invoice_number, created_at DESC
                """
            )
            rows = cursor.fetchall()

    return [
        {
            "invoice_number": row[0],
            "total_amount": row[1],
            "supplier_name": (row[2] or {}).get("supplier_name", "Unknown"),
        }
        for row in rows
    ]


def get_existing_invoice_keys() -> list[dict]:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT invoice_number, raw_json
                FROM invoices
                WHERE status IN ('candidate', 'posted')
                  AND invoice_number IS NOT NULL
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
                RETURNING id
                """,
                (payment_id, invoice_number, message),
            )
            reminder_id = cursor.fetchone()[0]
        database_connection.commit()

    return reminder_id


def get_reminder_draft(reminder_id: int) -> dict | None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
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
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, payment_id, invoice_number, message, status, created_at
                FROM reminder_drafts
                WHERE status = 'needs_approval'
                ORDER BY created_at ASC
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
        database_connection.commit()
