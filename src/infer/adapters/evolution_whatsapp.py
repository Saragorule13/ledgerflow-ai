import base64
import hmac
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from infer.adapters.whatsapp_media import WhatsAppMediaError
from infer.adapters.whatsapp_outbound import WhatsAppOutboundError
from infer.privacy.media import write_media
from infer.schemas.inbound import InboundMessage

logger = logging.getLogger(__name__)

MESSAGE_EVENTS = {"messages.upsert"}


def _json_request(url: str, payload: dict[str, Any], api_key: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "apikey": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def send_evolution_text(
    base_url: str,
    api_key: str,
    instance: str,
    recipient: str,
    text: str,
) -> dict[str, Any]:
    """Send a text through Evolution API (WHATSAPP-BUSINESS instance)."""
    number = "".join(character for character in recipient if character.isdigit() or character == "+")
    if not number:
        raise WhatsAppOutboundError("Recipient does not contain a phone number.")
    endpoint = (
        f"{base_url.rstrip('/')}/message/sendText/"
        f"{urllib.parse.quote(instance, safe='')}"
    )
    try:
        return _json_request(endpoint, {"number": number, "text": text}, api_key)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        logger.error("Evolution rejected outbound WhatsApp message: %s", detail)
        raise WhatsAppOutboundError(
            f"Evolution rejected the message (HTTP {error.code})."
        ) from error
    except (OSError, ValueError, json.JSONDecodeError) as error:
        logger.exception("Could not send WhatsApp message through Evolution")
        raise WhatsAppOutboundError(
            "Could not send WhatsApp message through Evolution."
        ) from error


def parse_evolution_event(payload: dict[str, Any]) -> InboundMessage | None:
    """Map an Evolution webhook event to an InboundMessage.

    Returns None for delivery/connection events and for outbound echoes
    (`fromMe`), so the caller can acknowledge them without processing.
    """
    event = str(payload.get("event") or "").casefold().replace("_", ".")
    if event not in MESSAGE_EVENTS:
        return None

    data = payload.get("data") or {}
    key = data.get("key") or {}
    if key.get("fromMe"):
        return None

    message_id = str(key.get("id") or "").strip()
    remote_jid = str(key.get("remoteJid") or "").strip()
    if not message_id or not remote_jid:
        return None
    sender_id = remote_jid.split("@", maxsplit=1)[0]

    message = data.get("message") or {}
    message_type = str(data.get("messageType") or "").casefold()

    conversation = message.get("conversation")
    extended = message.get("extendedTextMessage") or {}
    text = conversation or extended.get("text")

    if text is not None or message_type in {"conversation", "extendedtextmessage", "text"}:
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type="text",
            text=str(text).strip() if text else None,
        )

    if "imageMessage" in message or message_type in {"imagemessage", "image"}:
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type="image",
            media_id=message_id,
        )

    if "documentMessage" in message or message_type in {"documentmessage", "document"}:
        document = message.get("documentMessage") or {}
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type="document",
            media_id=message_id,
            filename=document.get("fileName") or document.get("title"),
        )

    if "audioMessage" in message or message_type in {"audiomessage", "audio"}:
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type="audio",
            media_id=message_id,
        )

    return InboundMessage(
        message_id=message_id,
        sender_id=sender_id,
        message_type="unknown",
    )


def evolution_media_key(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Return the raw message key Evolution needs to fetch the media bytes."""
    key = (payload.get("data") or {}).get("key")
    return key if isinstance(key, dict) else None


def download_evolution_media(
    base_url: str,
    api_key: str,
    instance: str,
    message_key: dict[str, Any],
    destination: Path,
) -> Path:
    """Fetch a media message as base64 from Evolution and write it to disk."""
    endpoint = (
        f"{base_url.rstrip('/')}/chat/getBase64FromMediaMessage/"
        f"{urllib.parse.quote(instance, safe='')}"
    )
    try:
        result = _json_request(endpoint, {"message": {"key": message_key}}, api_key)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise WhatsAppMediaError(
            f"Evolution could not fetch the media (HTTP {error.code}): {detail}"
        ) from error
    except (OSError, ValueError, json.JSONDecodeError) as error:
        raise WhatsAppMediaError("Evolution could not fetch the media.") from error

    encoded = result.get("base64") or result.get("data")
    if not encoded:
        raise WhatsAppMediaError("Evolution returned no media bytes.")
    if encoded.startswith("data:") and "," in encoded:
        encoded = encoded.split(",", maxsplit=1)[1]
    try:
        content = base64.b64decode(encoded)
    except (ValueError, TypeError) as error:
        raise WhatsAppMediaError("Evolution returned invalid base64 media.") from error

    destination.parent.mkdir(parents=True, exist_ok=True)
    return write_media(destination, content)


def verify_evolution_secret(provided: str | None, expected: str | None) -> bool:
    """Fail closed: no configured secret means no accepted webhook."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided, expected)
