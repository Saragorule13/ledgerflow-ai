from typing import Literal

from pydantic import BaseModel, Field


class InboundMessage(BaseModel):
    message_id: str
    sender_id: str
    message_type: Literal["image", "document", "audio", "text", "unknown"]
    media_id: str | None = None
    filename: str | None = None
    text: str | None = None
    language: str | None = None
    # WAHA poll votes are represented as inbound messages so they can use the
    # same queue, deduplication, and audit path as ordinary WhatsApp messages.
    poll_id: str | None = None
    poll_options: list[str] = Field(default_factory=list)

