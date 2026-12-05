import hashlib
import hmac
from typing import Any

from infer.schemas.inbound import InboundMessage


def verify_meta_signature(
    raw_body: bytes,
    signature_header: str | None,
    app_secret: str | None,
) -> bool:
    if not app_secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False

    expected = hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    received = signature_header.removeprefix("sha256=")
    return hmac.compare_digest(expected, received)


def parse_meta_message(payload: dict[str, Any]) -> InboundMessage:
    try:
        message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
        sender_id = message["from"]
        message_id = message["id"]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("Payload does not contain a WhatsApp message.") from error

    message_type = message.get("type", "unknown")
    if message_type == "image":
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type="image",
            media_id=message["image"]["id"],
        )

    if message_type == "document":
        document = message["document"]
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type="document",
            media_id=document["id"],
            filename=document.get("filename"),
        )

    if message_type == "audio":
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type="audio",
            media_id=message["audio"]["id"],
        )

    if message_type == "text":
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type="text",
            text=message.get("text", {}).get("body"),
        )

    return InboundMessage(
        message_id=message_id,
        sender_id=sender_id,
        message_type="unknown",
    )
