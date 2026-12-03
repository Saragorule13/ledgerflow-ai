from pathlib import Path

import pytest

from infer.adapters.voice_notes import VoiceNoteError, normalize_voice_note


def test_wav_voice_note_is_normalized(tmp_path):
    source = tmp_path / "note.wav"
    source.write_bytes(b"wav-bytes")

    result = normalize_voice_note(source, tmp_path / "normalized")

    assert result.name == "note.wav"
    assert result.read_bytes() == b"wav-bytes"


def test_missing_voice_note_is_rejected(tmp_path):
    with pytest.raises(VoiceNoteError, match="not found"):
        normalize_voice_note(tmp_path / "missing.ogg", tmp_path / "normalized")
