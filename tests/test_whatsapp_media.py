import json
from pathlib import Path

import pytest

from infer.adapters.whatsapp_media import WhatsAppMediaError, download_meta_media


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


def test_downloads_meta_media(monkeypatch, tmp_path):
    responses = [
        FakeResponse(json.dumps({"url": "https://media.example/demo"}).encode()),
        FakeResponse(b"invoice-bytes"),
    ]

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout: responses.pop(0),
    )

    destination = download_meta_media(
        "media-001",
        "access-token",
        tmp_path / "media" / "invoice.png",
    )

    assert destination.read_bytes() == b"invoice-bytes"


def test_missing_media_url_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout: FakeResponse(b"{}"),
    )

    with pytest.raises(WhatsAppMediaError, match="media URL"):
        download_meta_media("media-001", "access-token", Path(tmp_path) / "x")
