from typing import Literal

from pydantic import BaseModel


class InboundMessage(BaseModel):
    message_id: str
    sender_id: str
    message_type: Literal["image", "document", "audio", "text", "unknown"]
    media_id: str | None = None
    filename: str | None = None
    text: str | None = None
    language: str | None = None

