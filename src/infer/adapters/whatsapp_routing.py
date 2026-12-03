from typing import Literal

from infer.schemas.inbound import InboundMessage


class InboundRoute(str):
    pass


def route_inbound_message(
    message: InboundMessage,
) -> Literal["invoice", "voice", "text", "unsupported"]:
    if message.message_type in {"image", "document"}:
        return "invoice"
    if message.message_type == "audio":
        return "voice"
    if message.message_type == "text":
        return "text"
    return "unsupported"
