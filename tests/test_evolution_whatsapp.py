import base64
import json
from pathlib import Path

from infer.adapters.evolution_whatsapp import (
    download_evolution_media,
    evolution_media_key,
    parse_evolution_event,
    send_evolution_text,
    verify_evolution_secret,
)


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_args) -> bool:
        return False


def _captured_urlopen(monkeypatch, body: dict):
    captured: dict = {}

    def fake_urlopen(request, timeout=0):
        captured["url"] = request.full_url
        captured["headers"] = {key.lower(): value for key, value in request.header_items()}
        captured["body"] = json.loads(request.data.decode("utf-8")) if request.data else None
        captured["timeout"] = timeout
        return FakeResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(
        "infer.adapters.evolution_whatsapp.urllib.request.urlopen", fake_urlopen
    )
    return captured


def test_parses_text_message():
    message = parse_evolution_event(
        {
            "event": "messages.upsert",
            "instance": "ledgerflow",
            "data": {
                "key": {
                    "remoteJid": "919999999999@s.whatsapp.net",
                    "fromMe": False,
                    "id": "ABC123",
                },
                "messageType": "conversation",
                "message": {"conversation": "hi"},
            },
        }
    )

    assert message is not None
    assert message.message_id == "ABC123"
    assert message.sender_id == "919999999999"
    assert message.message_type == "text"
    assert message.text == "hi"


def test_parses_extended_text_message():
    message = parse_evolution_event(
        {
            "event": "MESSAGES_UPSERT",
            "data": {
                "key": {"remoteJid": "9199@s.whatsapp.net", "id": "M1"},
                "message": {"extendedTextMessage": {"text": "Hi there"}},
            },
        }
    )

    assert message is not None
    assert message.message_type == "text"
    assert message.text == "Hi there"


def test_parses_media_messages():
    image = parse_evolution_event(
        {
            "event": "messages.upsert",
            "data": {
                "key": {"remoteJid": "9199@s.whatsapp.net", "id": "M2"},
                "message": {"imageMessage": {"caption": "invoice"}},
            },
        }
    )
    document = parse_evolution_event(
        {
            "event": "messages.upsert",
            "data": {
                "key": {"remoteJid": "9199@s.whatsapp.net", "id": "M3"},
                "message": {"documentMessage": {"fileName": "bill.pdf"}},
            },
        }
    )
    audio = parse_evolution_event(
        {
            "event": "messages.upsert",
            "data": {
                "key": {"remoteJid": "9199@s.whatsapp.net", "id": "M4"},
                "message": {"audioMessage": {"seconds": 3}},
            },
        }
    )

    assert image is not None and image.message_type == "image"
    assert document is not None and document.message_type == "document"
    assert document.filename == "bill.pdf"
    assert audio is not None and audio.message_type == "audio"


def test_ignores_outbound_and_non_message_events():
    assert (
        parse_evolution_event(
            {
                "event": "messages.upsert",
                "data": {
                    "key": {"remoteJid": "9199@s.whatsapp.net", "fromMe": True, "id": "M5"},
                    "message": {"conversation": "echo"},
                },
            }
        )
        is None
    )
    assert parse_evolution_event({"event": "connection.update", "data": {}}) is None


def test_evolution_media_key_extracts_key():
    payload = {"data": {"key": {"id": "M1", "remoteJid": "r"}}}
    assert evolution_media_key(payload) == {"id": "M1", "remoteJid": "r"}
    assert evolution_media_key({"data": {}}) is None


def test_verifies_evolution_secret():
    assert verify_evolution_secret("abc", "abc")
    assert not verify_evolution_secret("abc", "def")
    assert not verify_evolution_secret(None, "abc")
    assert not verify_evolution_secret("abc", None)


def test_send_evolution_text_builds_request(monkeypatch):
    captured = _captured_urlopen(monkeypatch, {"key": {"id": "SENT"}})

    response = send_evolution_text(
        "http://localhost:8080/", "secret-key", "ledgerflow", "+91 99999 99999", "hello"
    )

    assert response == {"key": {"id": "SENT"}}
    assert captured["url"] == "http://localhost:8080/message/sendText/ledgerflow"
    assert captured["headers"]["apikey"] == "secret-key"
    assert captured["body"] == {"number": "+919999999999", "text": "hello"}


def test_download_evolution_media_decodes_base64(monkeypatch, tmp_path: Path):
    encoded = base64.b64encode(b"%PDF-1.4 demo").decode("ascii")
    _captured_urlopen(monkeypatch, {"base64": encoded})

    destination = tmp_path / "invoice.pdf"
    result = download_evolution_media(
        "http://localhost:8080",
        "secret",
        "ledgerflow",
        {"id": "M1", "remoteJid": "9199@s.whatsapp.net"},
        destination,
    )

    assert result == destination
    assert destination.read_bytes() == b"%PDF-1.4 demo"
