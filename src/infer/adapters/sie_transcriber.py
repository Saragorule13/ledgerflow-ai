from pathlib import Path
from typing import Any

from infer.adapters.sie_client import (
    CORE_PROVISION_TIMEOUT_S,
    SIEUnavailableError,
    call_sie,
    model,
)
from infer.privacy.media import read_media

# Whisper large-v3-turbo handles Hindi and Hinglish; Parakeet v3 covers
# European languages only. Override with SIE_MODEL_SPEECH if needed.
SIE_SPEECH_MODEL = model("speech")


class TranscriptionError(RuntimeError):
    """Raised when SIE cannot transcribe a voice note."""


def transcribe_voice_note(
    audio_path: Path,
    client: Any | None = None,
) -> str:
    if not audio_path.is_file():
        raise TranscriptionError(f"Audio file not found: {audio_path}")

    audio_bytes = read_media(audio_path) if audio_path.suffix == ".enc" else audio_path.read_bytes()
    if not audio_bytes:
        raise TranscriptionError("Audio file is empty.")

    try:
        result = call_sie(
            "speech to text",
            lambda sie: sie.extract(
                SIE_SPEECH_MODEL,
                {"audio": {"data": audio_bytes, "format": "wav"}},
                provision_timeout_s=CORE_PROVISION_TIMEOUT_S,
            ),
            client=client,
        )
        transcript = (result.get("data") or {}).get("text", "").strip()
    except (SIEUnavailableError, AttributeError, TypeError) as error:
        raise TranscriptionError(f"SIE speech transcription failed: {error}") from error

    # Whisper returns "." or similar for silence; treat punctuation-only as empty.
    if not any(character.isalnum() for character in transcript):
        raise TranscriptionError("SIE returned an empty transcript.")

    return transcript
