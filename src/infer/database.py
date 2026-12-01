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