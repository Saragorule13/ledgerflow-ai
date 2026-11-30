from collections.abc import Generator

import psycopg
from psycopg.types.json import Json

from infer.config import get_settings


def get_connection() -> psycopg.Connection:
    return psycopg.connect(get_settings().database_url)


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


def save_approval_run(run_id: str, candidate: dict) -> None:
    with get_connection() as database_connection:
        with database_connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO approval_runs (run_id, candidate)
                VALUES (%s, %s)
                """,
                (run_id, Json(candidate)),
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
