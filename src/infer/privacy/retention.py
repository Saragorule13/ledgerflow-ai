"""Retention and purge operations.

Media and message bodies are deleted from the hot database/filesystem at the
configured windows. Audit history is only reported by default; purging it
requires an explicit flag and an archive, because deleting audit rows changes
what the hash chain can verify.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from infer.config import get_settings
from infer.database import get_connection


def purge_media(*, dry_run: bool = True) -> dict:
    now = datetime.now(UTC)
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, path FROM privacy_media
            WHERE expires_at IS NOT NULL AND expires_at < %s AND deleted_at IS NULL
            """,
            (now,),
        )
        rows = cursor.fetchall()
        if not dry_run:
            for media_id, path in rows:
                try:
                    Path(path).unlink(missing_ok=True)
                finally:
                    cursor.execute(
                        "UPDATE privacy_media SET deleted_at = now() WHERE id = %s",
                        (media_id,),
                    )
            connection.commit()
    return {"expired": len(rows), "applied": not dry_run}


def redact_expired_messages(*, dry_run: bool = True) -> dict:
    now = datetime.now(UTC)
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT COUNT(*) FROM whatsapp_messages
            WHERE expires_at IS NOT NULL AND expires_at < %s
              AND (message_text IS NOT NULL OR response_text IS NOT NULL
                   OR raw_text_encrypted IS NOT NULL
                   OR response_text_encrypted IS NOT NULL)
            """,
            (now,),
        )
        expired = cursor.fetchone()[0]
        if not dry_run:
            cursor.execute(
                """
                UPDATE whatsapp_messages
                SET message_text = CASE
                        WHEN message_text IS NULL THEN NULL
                        ELSE '[EXPIRED]'
                    END,
                    response_text = CASE
                        WHEN response_text IS NULL THEN NULL
                        ELSE '[EXPIRED]'
                    END,
                    raw_text_encrypted = NULL,
                    response_text_encrypted = NULL,
                    processing_error = NULL
                WHERE expires_at IS NOT NULL AND expires_at < %s
                """,
                (now,),
            )
            connection.commit()
    return {"expired": expired, "applied": not dry_run}


def audit_retention_report() -> dict:
    cutoff = datetime.now(UTC) - timedelta(
        days=get_settings().privacy_audit_retention_days
    )
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) FROM audit_events WHERE created_at < %s", (cutoff,)
        )
        return {
            "older_than_retention": cursor.fetchone()[0],
            "retention_days": get_settings().privacy_audit_retention_days,
            "note": "Audit rows are not deleted automatically; archive before purging.",
        }


def run_maintenance(*, dry_run: bool = True) -> dict:
    return {
        "media": purge_media(dry_run=dry_run),
        "messages": redact_expired_messages(dry_run=dry_run),
        "audit": audit_retention_report(),
        "dry_run": dry_run,
    }
