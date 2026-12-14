import base64
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from infer.adapters.whatsapp_outbound import WhatsAppOutboundError
from infer.privacy.media import write_media
from infer.schemas.inbound import InboundMessage

logger = logging.getLogger(__name__)


def _whatsapp_address(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    if not digits:
        raise ValueError("WhatsApp address does not contain a phone number")
    return f"whatsapp:+{digits}"


def parse_twilio_message(form: dict[str, Any]) -> InboundMessage:
    message_sid = str(form.get("MessageSid", "")).strip()
    sender = str(form.get("From", "")).strip()
    if not message_sid or not sender:
        raise ValueError("Twilio payload does not contain a message SID and sender.")

    media_url = str(form.get("MediaUrl0", "")).strip() or None
    media_type = str(form.get("MediaContentType0", "")).lower()
    body = str(form.get("Body", "")).strip() or None
    if media_url:
        message_type = "document" if "pdf" in media_type else "image"
        return InboundMessage(
            message_id=message_sid,
            sender_id="".join(character for character in sender if character.isdigit()),
            message_type=message_type,
            media_id=media_url,
            filename=None,
            text=body,
        )

    return InboundMessage(
        message_id=message_sid,
        sender_id="".join(character for character in sender if character.isdigit()),
        message_type="text",
        text=body,
    )


def verify_twilio_signature(
    url: str,
    form: dict[str, Any],
    signature: str | None,
    auth_token: str | None,
) -> bool:
    if not auth_token:
        return False
    if not signature:
        return False
    values = "".join(
        f"{key}{form[key]}" for key in sorted(form)
    )
    expected = base64.b64encode(
        hmac.new(
            auth_token.encode("utf-8"),
            (url + values).encode("utf-8"),
            hashlib.sha1,
        ).digest()
    ).decode("ascii")
    return hmac.compare_digest(expected, signature)


def send_twilio_message(
    account_sid: str,
    auth_token: str,
    from_number: str,
    recipient: str,
    text: str,
    content_sid: str | None = None,
    include_content_variables: bool = False,
) -> dict[str, Any]:
    endpoint = (
        f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
    )
    parameters = {
        "From": _whatsapp_address(from_number),
        "To": _whatsapp_address(recipient),
    }
    if content_sid:
        parameters["ContentSid"] = content_sid
        if include_content_variables:
            parameters["ContentVariables"] = json.dumps(
                {"1": text},
                ensure_ascii=False,
            )
    else:
        parameters["Body"] = text
    payload = urllib.parse.urlencode(parameters).encode("utf-8")
    credentials = base64.b64encode(
        f"{account_sid}:{auth_token}".encode()
    ).decode("ascii")
    request = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        logger.error("Twilio rejected outbound WhatsApp message: %s", detail)
        raise WhatsAppOutboundError(
            f"Twilio rejected the message (HTTP {error.code})."
        ) from error
    except (OSError, ValueError) as error:
        raise WhatsAppOutboundError("Could not send WhatsApp message through Twilio.") from error


def download_twilio_media(
    media_url: str,
    account_sid: str,
    auth_token: str,
    destination: Path,
) -> Path:
    credentials = base64.b64encode(
        f"{account_sid}:{auth_token}".encode()
    ).decode("ascii")
    request = urllib.request.Request(
        media_url,
        headers={"Authorization": f"Basic {credentials}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            content = response.read()
    except OSError as error:
        raise WhatsAppOutboundError("Could not download Twilio media.") from error
    destination.parent.mkdir(parents=True, exist_ok=True)
    return write_media(destination, content)
