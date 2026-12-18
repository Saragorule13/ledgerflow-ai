import hmac
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from infer.adapters.file_upload import MAX_UPLOAD_BYTES
from infer.adapters.whatsapp_media import WhatsAppMediaError
from infer.adapters.whatsapp_outbound import WhatsAppOutboundError
from infer.privacy.media import write_media
from infer.schemas.inbound import InboundMessage

logger = logging.getLogger(__name__)

MESSAGE_EVENTS = {"message", "poll.vote", "poll.vote.failed"}


def _waha_chat_id(recipient: str) -> str:
    number = "".join(character for character in recipient if character.isdigit())
    if not number:
        raise WhatsAppOutboundError("Recipient does not contain a phone number.")
    if "@" in recipient:
        return recipient
    # WAHA/WhatsApp Web can deliver a hidden Local Identifier (LID) as a
    # numeric sender. Rebuilding that value as a phone JID causes WAHA's
    # WEBJS engine to fail with "No LID for user". Indian phone numbers used
    # by LedgerFlow are 12 digits with the country code; longer numeric IDs
    # are routed as LIDs unless the caller supplies an explicit suffix.
    suffix = "lid" if len(number) > 13 else "c.us"
    return f"{number}@{suffix}"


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


def send_waha_poll(
    base_url: str,
    api_key: str | None,
    session: str,
    recipient: str,
    question: str,
    options: list[str],
) -> dict[str, Any]:
    """Send a single-choice poll through WAHA.

    This is intentionally used only by the demo approval flow. The returned
    message id is stored with the chat session so a later poll vote can be
    bound to the exact invoice approval that produced it.
    """
    if len(options) < 2:
        raise WhatsAppOutboundError("A WAHA poll needs at least two options.")
    endpoint = f"{base_url.rstrip('/')}/api/sendPoll"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["X-Api-Key"] = api_key
    payload = {
        "session": session,
        "chatId": _waha_chat_id(recipient),
        "poll": {
            "name": question,
            "options": options,
            "multipleAnswers": False,
        },
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        logger.error("WAHA rejected outbound poll: %s", detail)
        raise WhatsAppOutboundError(
            f"WAHA rejected the poll (HTTP {error.code})."
        ) from error
    except (OSError, ValueError, json.JSONDecodeError) as error:
        logger.exception("Could not send poll through WAHA")
        raise WhatsAppOutboundError("Could not send poll through WAHA.") from error
def parse_waha_event(payload: dict[str, Any]) -> InboundMessage | None:
    """Map a WAHA webhook event to an InboundMessage."""
    event = str(payload.get("event") or "").casefold()
    if event not in MESSAGE_EVENTS:
        return None

    data = payload.get("payload") or {}

    if event in {"poll.vote", "poll.vote.failed"}:
        vote = data.get("vote") or data
        poll = data.get("poll") or {}
        if vote.get("fromMe"):
            return None
        message_id = str(vote.get("id") or data.get("id") or "").strip()
        sender = str(vote.get("from") or data.get("from") or "").strip()
        poll_id = str(poll.get("id") or data.get("pollId") or "").strip()
        if not message_id or not sender or not poll_id:
            return None
        selected = vote.get("selectedOptions") or []
        if not isinstance(selected, list):
            selected = [str(selected)]
        return InboundMessage(
            message_id=message_id,
            sender_id=sender.split("@", maxsplit=1)[0],
            message_type="text",
            text=str(selected[0]) if selected else None,
            poll_id=poll_id,
            poll_options=[str(option) for option in selected],
        )

    if data.get("fromMe"):
        return None

    message_id = str(data.get("id") or "").strip()
    sender = str(data.get("from") or "").strip()
    if not message_id or not sender:
        return None
    sender_id = sender.split("@", maxsplit=1)[0]

    media = data.get("media") or {}
    if data.get("hasMedia") or media:
        mimetype = str(media.get("mimetype") or "").casefold()
        filename = str(media.get("filename") or "")
        extension = Path(filename).suffix.casefold()
        if mimetype == "application/pdf" or (
            mimetype.startswith("application/") and "pdf" in mimetype
        ):
            message_type = "document"
        elif mimetype.startswith("audio/"):
            message_type = "audio"
        elif mimetype.startswith("image/"):
            message_type = "image"
        elif extension == ".pdf":
            message_type = "document"
        elif extension in {".ogg", ".opus", ".wav", ".mp3", ".m4a"}:
            message_type = "audio"
        elif extension in {".jpg", ".jpeg", ".png", ".webp"}:
            message_type = "image"
        else:
            message_type = "unknown"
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
        parsed = urlsplit(media_id)
        base = urlsplit(base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or parsed.netloc.casefold() != base.netloc.casefold()
        ):
            raise WhatsAppMediaError(
                "WAHA media URL does not match the configured WAHA server."
            )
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
            content = response.read(MAX_UPLOAD_BYTES + 1)
    except (OSError, urllib.error.HTTPError) as error:
        raise WhatsAppMediaError("Could not download WAHA media.") from error
    if len(content) > MAX_UPLOAD_BYTES:
        raise WhatsAppMediaError("WAHA media is larger than the 10 MB limit.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    return write_media(destination, content)


def verify_waha_secret(provided: str | None, expected: str | None) -> bool:
    """Fail closed: no configured secret means no accepted webhook."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided, expected)
