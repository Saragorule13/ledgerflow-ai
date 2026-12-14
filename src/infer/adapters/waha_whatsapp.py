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

MESSAGE_EVENTS = {"message"}


def _waha_chat_id(recipient: str) -> str:
    number = "".join(character for character in recipient if character.isdigit())
    if not number:
        raise WhatsAppOutboundError("Recipient does not contain a phone number.")
    return recipient if "@" in recipient else f"{number}@c.us"


def send_waha_text(
    base_url: str,
    api_key: str | None,
    session: str,
    recipient: str,
    text: str,
) -> dict[str, Any]:
    """Send a text through a self-hosted WAHA instance."""
    endpoint = f"{base_url.rstrip('/')}/api/sendText"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["X-Api-Key"] = api_key
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(
            {"session": session, "chatId": _waha_chat_id(recipient), "text": text}
        ).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        logger.error("WAHA rejected outbound WhatsApp message: %s", detail)
        raise WhatsAppOutboundError(
            f"WAHA rejected the message (HTTP {error.code})."
        ) from error
    except (OSError, ValueError, json.JSONDecodeError) as error:
        logger.exception("Could not send WhatsApp message through WAHA")
        raise WhatsAppOutboundError(
            "Could not send WhatsApp message through WAHA."
        ) from error


def parse_waha_event(payload: dict[str, Any]) -> InboundMessage | None:
    """Map a WAHA webhook event to an InboundMessage."""
    event = str(payload.get("event") or "").casefold()
    if event not in MESSAGE_EVENTS:
        return None

    data = payload.get("payload") or {}
    if data.get("fromMe"):
        return None

    message_id = str(data.get("id") or "").strip()
    sender = str(data.get("from") or "").strip()
    if not message_id or not sender:
        return None
    sender_id = sender.split("@", maxsplit=1)[0]

    media = data.get("media") or {}
    if data.get("hasMedia") or media:
        mimetype = str(media.get("mimetype") or "").lower()
        if "pdf" in mimetype or media.get("filename"):
            message_type = "document"
        elif mimetype.startswith("audio/"):
            message_type = "audio"
        else:
            message_type = "image"
        return InboundMessage(
            message_id=message_id,
            sender_id=sender_id,
            message_type=message_type,
            media_id=media.get("url") or message_id,
            filename=media.get("filename"),
            text=(data.get("body") or None),
        )

    return InboundMessage(
        message_id=message_id,
        sender_id=sender_id,
        message_type="text",
        text=(data.get("body") or None),
    )


def download_waha_media(
    base_url: str,
    api_key: str | None,
    session: str,
    media_id: str,
    destination: Path,
) -> Path:
    """Download a WAHA media message, either from its URL or the media endpoint."""
    if media_id.startswith(("http://", "https://")):
        url = media_id
    else:
        url = (
            f"{base_url.rstrip('/')}/api/{urllib.parse.quote(session, safe='')}"
            f"/media/{urllib.parse.quote(media_id, safe='')}"
        )
    headers = {"X-Api-Key": api_key} if api_key else {}
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            content = response.read()
    except (OSError, urllib.error.HTTPError) as error:
        raise WhatsAppMediaError("Could not download WAHA media.") from error

    destination.parent.mkdir(parents=True, exist_ok=True)
    return write_media(destination, content)


def verify_waha_secret(provided: str | None, expected: str | None) -> bool:
    """Fail closed: no configured secret means no accepted webhook."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided, expected)
