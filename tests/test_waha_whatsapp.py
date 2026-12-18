import json
from pathlib import Path

import pytest

from infer.adapters.waha_whatsapp import (
    download_waha_media,
    parse_waha_event,
    send_waha_poll,
    send_waha_text,
    verify_waha_secret,
)
from infer.adapters.whatsapp_media import WhatsAppMediaError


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


def test_parses_image_with_filename_as_image_not_document():
    message = parse_waha_event(
        {
            "event": "message",
            "payload": {
                "id": "M-IMG",
                "from": "919999999999@c.us",
                "hasMedia": True,
                "media": {
                    "url": "http://localhost:3001/api/files/demo.png",
                    "mimetype": "image/png",
                    "filename": "2_Hinglish_Invoice_Photo.png",
                },
            },
        }
    )

    assert message is not None
    assert message.message_type == "image"
    assert message.filename == "2_Hinglish_Invoice_Photo.png"


def test_parses_audio_with_filename_and_extension_fallback():
    audio = parse_waha_event(
        {
            "event": "message",
            "payload": {
                "id": "M-AUDIO",
                "from": "919999999999@c.us",
                "hasMedia": True,
                "media": {
                    "mimetype": "audio/ogg; codecs=opus",
                    "filename": "voice.ogg",
                    "url": "https://waha.example/media/A",
                },
            },
        }
    )
    fallback = parse_waha_event(
        {
            "event": "message",
            "payload": {
                "id": "M-PNG",
                "from": "919999999999@c.us",
                "hasMedia": True,
                "media": {"filename": "invoice.PNG", "url": "https://waha.example/media/P"},
            },
        }
    )

    assert audio is not None and audio.message_type == "audio"
    assert fallback is not None and fallback.message_type == "image"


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


def test_send_waha_text_routes_numeric_lid_as_lid(monkeypatch):
    captured = _captured_urlopen(monkeypatch, {"id": "SENT"})

    send_waha_text(
        "http://localhost:3000", "waha-key", "default", "168547703603309", "hello"
    )

    assert captured["body"]["chatId"] == "168547703603309@lid"


def test_parses_poll_vote():
    message = parse_waha_event(
        {
            "event": "poll.vote",
            "payload": {
                "id": "V1",
                "from": "919999999999@c.us",
                "poll": {"id": "P1"},
                "selectedOptions": ["Approve invoice"],
            },
        }
    )

    assert message is not None
    assert message.poll_id == "P1"
    assert message.poll_options == ["Approve invoice"]
    assert message.text == "Approve invoice"


def test_send_waha_poll_builds_single_choice_request(monkeypatch):
    captured = _captured_urlopen(monkeypatch, {"id": "POLL-1"})

    response = send_waha_poll(
        "http://localhost:3000",
        "waha-key",
        "default",
        "919999999999",
        "Choose an action",
        ["Approve invoice", "Reject invoice", "Review invoice"],
    )

    assert response == {"id": "POLL-1"}
    assert captured["url"] == "http://localhost:3000/api/sendPoll"
    assert captured["body"] == {
        "session": "default",
        "chatId": "919999999999@c.us",
        "poll": {
            "name": "Choose an action",
            "options": ["Approve invoice", "Reject invoice", "Review invoice"],
            "multipleAnswers": False,
        },
    }


def test_download_waha_media_writes_bytes(monkeypatch, tmp_path: Path):
    class RawResponse:
        def read(self, *_args):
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


def test_download_waha_media_rejects_off_origin_url_without_sending_api_key(
    monkeypatch, tmp_path
):
    calls = []
    monkeypatch.setattr(
        "infer.adapters.waha_whatsapp.urllib.request.urlopen",
        lambda *args, **kwargs: calls.append(args),
    )

    with pytest.raises(WhatsAppMediaError, match="does not match"):
        download_waha_media(
            "http://localhost:3000",
            "secret-key",
            "default",
            "https://evil.example/media",
            tmp_path / "media.jpg",
        )
    assert calls == []
