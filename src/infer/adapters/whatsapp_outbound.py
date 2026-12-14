import json
import logging
import re
import urllib.error
import urllib.request
from typing import Any, Literal

from infer.rules.reply_rules import validate_outgoing_message

logger = logging.getLogger(__name__)


class WhatsAppOutboundError(RuntimeError):
    """Raised when an outbound WhatsApp message cannot be sent."""


def build_approval_message(
    recipient: str,
    approval_id: str,
    summary: str,
) -> dict[str, Any]:
    guard = validate_outgoing_message(summary)
    if guard.status == "hold":
        raise WhatsAppOutboundError(guard.reason)

    return {
        "messaging_product": "whatsapp",
        "to": recipient,
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": summary},
            "action": {
                "buttons": [
                    {
                        "type": "reply",
                        "reply": {
                            "id": f"approve:{approval_id}",
                            "title": "Approve",
                        },
                    },
                    {
                        "type": "reply",
                        "reply": {
                            "id": f"reject:{approval_id}",
                            "title": "Reject",
                        },
                    },
                ]
            },
        },
    }


_TEXT_APPROVAL = re.compile(
    r"^(approve|reject)\s+((?:invoice|reminder)-[A-Za-z0-9_-]+)$",
    re.IGNORECASE,
)


def build_text_approval_prompt(approval_id: str, summary: str) -> str:
    """Build a Cloud API-safe approval prompt (text, no interactive buttons)."""
    guard = validate_outgoing_message(summary)
    if guard.status == "hold":
        raise WhatsAppOutboundError(guard.reason)
    return (
        f"{summary}\n\n"
        f'Reply "APPROVE {approval_id}" or "REJECT {approval_id}".'
    )


def parse_text_approval(
    text: str,
) -> tuple[str, Literal["approve", "reject"]] | None:
    """Parse a text approval reply like `APPROVE invoice-<run_id>`."""
    match = _TEXT_APPROVAL.match((text or "").strip())
    if match is None:
        return None
    decision: Literal["approve", "reject"] = (
        "approve" if match.group(1).casefold() == "approve" else "reject"
    )
    return match.group(2), decision


def build_text_message(recipient: str, text: str) -> dict[str, Any]:
    guard = validate_outgoing_message(text)
    if guard.status == "hold":
        raise WhatsAppOutboundError(guard.reason)
    return {
        "messaging_product": "whatsapp",
        "to": recipient,
        "type": "text",
        "text": {"preview_url": False, "body": text},
    }


def parse_approval_reply(payload: dict[str, Any]) -> tuple[str, Literal["approve", "reject"]]:
    try:
        reply_id = payload["entry"][0]["changes"][0]["value"]["messages"][0][
            "interactive"
        ]["button_reply"]["id"]
        decision, approval_id = reply_id.split(":", maxsplit=1)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise ValueError("Payload does not contain an approval button reply.") from error

    if decision not in {"approve", "reject"} or not approval_id:
        raise ValueError("Approval button reply is invalid.")

    return approval_id, decision


def send_meta_message(
    phone_number_id: str,
    access_token: str,
    message: dict[str, Any],
    graph_api_version: str = "v24.0",
) -> dict[str, Any]:
    request = urllib.request.Request(
        f"https://graph.facebook.com/{graph_api_version}/{phone_number_id}/messages",
        data=json.dumps(message).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        try:
            detail = error.read().decode("utf-8", errors="replace")
        except OSError:
            detail = error.reason or "unknown HTTP error"
        logger.error("Meta WhatsApp API rejected outbound message: %s", detail)
        raise WhatsAppOutboundError(
            f"Meta WhatsApp API rejected the message (HTTP {error.code})."
        ) from error
    except (OSError, json.JSONDecodeError) as error:
        logger.exception("Could not send WhatsApp message through Meta")
        raise WhatsAppOutboundError("Could not send WhatsApp message.") from error
