import hashlib
import hmac
import json

from infer.adapters.whatsapp import parse_meta_message, verify_meta_signature


def image_payload():
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "919999999999",
                                    "id": "wamid.demo-001",
                                    "type": "image",
                                    "image": {"id": "media-001"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }


def test_parses_meta_image_message():
    message = parse_meta_message(image_payload())

    assert message.message_id == "wamid.demo-001"
    assert message.sender_id == "919999999999"
    assert message.message_type == "image"
    assert message.media_id == "media-001"


def test_verifies_meta_signature():
    body = json.dumps(image_payload()).encode()
    secret = "demo-secret"
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    assert verify_meta_signature(body, f"sha256={digest}", secret)
    assert not verify_meta_signature(body, "sha256=invalid", secret)


def test_missing_message_is_rejected():
    try:
        parse_meta_message({"entry": []})
    except ValueError as error:
        assert "does not contain" in str(error)
    else:
        raise AssertionError("Expected malformed WhatsApp payload to fail")
