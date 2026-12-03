from pathlib import Path

import pytest

from infer.adapters.sie_transcriber import (
    SIE_SPEECH_MODEL,
    TranscriptionError,
    transcribe_voice_note,
)


class FakeSIEClient:
    def __init__(self):
        self.model = None
        self.item = None

    def extract(self, model, item):
        self.model = model
        self.item = item
        return {"data": {"text": "Payment kar dena hai"}}


def test_transcribes_wav_with_sie(tmp_path):
    audio = tmp_path / "note.wav"
    audio.write_bytes(b"wav-bytes")
    client = FakeSIEClient()

    transcript = transcribe_voice_note(audio, client=client)

    assert transcript == "Payment kar dena hai"
    assert client.model == SIE_SPEECH_MODEL
    assert client.item["audio"]["format"] == "wav"
    assert client.item["audio"]["data"] == b"wav-bytes"


def test_empty_audio_is_rejected(tmp_path):
    audio = tmp_path / "empty.wav"
    audio.write_bytes(b"")

    with pytest.raises(TranscriptionError, match="empty"):
        transcribe_voice_note(audio, client=FakeSIEClient())
