import json
from pathlib import Path

from infer.adapters.waha_whatsapp import (
    download_waha_media,
    parse_waha_event,
    send_waha_text,
    verify_waha_secret,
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
        return FakeResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(
        "infer.adapters.waha_whatsapp.urllib.request.urlopen", fake_urlopen
    )
    return captured


def test_parses_text_message():
    message = parse_waha_event(
        {
            "event": "message",
            "session": "default",
            "payload": {
                "id": "M1",
                "from": "919999999999@c.us",
                "fromMe": False,
                "body": "hi",
                "hasMedia": False,
            },
        }
    )

    assert message is not None
    assert message.message_id == "M1"
    assert message.sender_id == "919999999999"
    assert message.message_type == "text"
    assert message.text == "hi"


def test_parses_media_message():
    message = parse_waha_event(
        {
            "event": "message",
            "payload": {
                "id": "M2",
                "from": "919999999999@c.us",
                "hasMedia": True,
                "media": {
                    "url": "https://waha.example/media/M2",
                    "mimetype": "application/pdf",
                    "filename": "bill.pdf",
                },
            },
        }
    )

    assert message is not None
    assert message.message_type == "document"
    assert message.media_id == "https://waha.example/media/M2"
    assert message.filename == "bill.pdf"


def test_ignores_outbound_and_other_events():
    assert (
        parse_waha_event(
            {
                "event": "message",
                "payload": {"id": "M3", "from": "9199@c.us", "fromMe": True, "body": "echo"},
            }
        )
        is None
    )
    assert parse_waha_event({"event": "session.status", "payload": {}}) is None


def test_verifies_waha_secret():
    assert verify_waha_secret("abc", "abc")
    assert not verify_waha_secret("abc", "def")
    assert not verify_waha_secret(None, "abc")


def test_send_waha_text_builds_request(monkeypatch):
    captured = _captured_urlopen(monkeypatch, {"id": "SENT"})

    response = send_waha_text(
        "http://localhost:3000/", "waha-key", "default", "919999999999", "hello"
    )

    assert response == {"id": "SENT"}
    assert captured["url"] == "http://localhost:3000/api/sendText"
    assert captured["headers"]["x-api-key"] == "waha-key"
    assert captured["body"] == {
        "session": "default",
        "chatId": "919999999999@c.us",
        "text": "hello",
    }


def test_download_waha_media_writes_bytes(monkeypatch, tmp_path: Path):
    class RawResponse:
        def read(self):
            return b"image-bytes"

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(
        "infer.adapters.waha_whatsapp.urllib.request.urlopen",
        lambda request, timeout=0: RawResponse(),
    )

    destination = tmp_path / "photo.jpg"
    download_waha_media("http://localhost:3000", "key", "default", "M9", destination)

    assert destination.read_bytes() == b"image-bytes"
