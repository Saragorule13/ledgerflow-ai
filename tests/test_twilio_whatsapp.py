import base64
import hashlib
import hmac

from infer.adapters.twilio_whatsapp import (
    parse_twilio_message,
    verify_twilio_signature,
)


def test_parses_twilio_text_message():
    message = parse_twilio_message(
        {
            "MessageSid": "SM-demo-001",
            "From": "whatsapp:+919373221162",
            "Body": "START",
        }
    )

    assert message.message_id == "SM-demo-001"
    assert message.sender_id == "919373221162"
    assert message.message_type == "text"
    assert message.text == "START"


def test_parses_twilio_media_message():
    message = parse_twilio_message(
        {
            "MessageSid": "SM-demo-002",
            "From": "whatsapp:+919373221162",
            "Body": "invoice",
            "MediaUrl0": "https://api.twilio.com/media/demo",
            "MediaContentType0": "application/pdf",
        }
    )

    assert message.message_type == "document"
    assert message.media_id == "https://api.twilio.com/media/demo"


def test_verifies_twilio_signature():
    url = "https://example.com/webhook/twilio/whatsapp"
    form = {"Body": "START", "From": "whatsapp:+919373221162"}
    auth_token = "demo-token"
    data = url + "BodySTARTFromwhatsapp:+919373221162"
    signature = base64.b64encode(
        hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()
    ).decode()

    assert verify_twilio_signature(url, form, signature, auth_token)
    assert not verify_twilio_signature(url, form, "invalid", auth_token)


def test_missing_twilio_auth_token_fails_closed():
    assert not verify_twilio_signature("https://example.com", {}, None, None)
