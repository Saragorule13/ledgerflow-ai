"""Redact historical WhatsApp message text.

New messages are already redacted on write. This one-off tool protects rows
created before the privacy layer existed. Run with --dry-run first.
"""

import argparse

from infer.config import get_settings
from infer.database import get_connection
from infer.privacy.crypto import encrypt_text
from infer.privacy.pii import redact


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT message_id, message_text, response_text
            FROM whatsapp_messages
            WHERE raw_text_encrypted IS NULL
              AND (message_text IS NOT NULL OR response_text IS NOT NULL)
            """
        )
        rows = cursor.fetchall()
        print(f"{len(rows)} message row(s) found")
        if not args.apply:
            return
        for message_id, text, response in rows:
            raw = encrypt_text(
                text, "message", str(message_id).encode("utf-8")
            )
            raw_response = encrypt_text(
                response, "message", f"response:{message_id}".encode("utf-8")
            )
            cursor.execute(
                """
                UPDATE whatsapp_messages
                SET message_text = %s,
                    response_text = %s,
                    raw_text_encrypted = COALESCE(%s, raw_text_encrypted),
                    response_text_encrypted = COALESCE(
                        %s, response_text_encrypted
                    ),
                    text_key_version = %s,
                    redacted_at = now()
                WHERE message_id = %s
                """,
                (
                    redact(text, "storage") if text else text,
                    redact(response, "storage") if response else response,
                    raw,
                    raw_response,
                    settings.privacy_key_version if raw or raw_response else None,
                    message_id,
                ),
            )
        connection.commit()
    print("history redacted")


if __name__ == "__main__":
    main()
