from infer.adapters.whatsapp_routing import route_inbound_message
from infer.schemas.inbound import InboundMessage


def test_media_messages_route_to_invoice_pipeline():
    message = InboundMessage(
        message_id="wamid-1",
        sender_id="919999999999",
        message_type="image",
        media_id="media-1",
    )

    assert route_inbound_message(message) == "invoice"


def test_audio_routes_to_voice_pipeline():
    message = InboundMessage(
        message_id="wamid-2",
        sender_id="919999999999",
        message_type="audio",
        media_id="media-2",
    )

    assert route_inbound_message(message) == "voice"
