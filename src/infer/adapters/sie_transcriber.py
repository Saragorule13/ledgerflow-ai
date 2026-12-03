import os
from pathlib import Path
from typing import Any

from sie_sdk import SIEClient


SIE_SPEECH_MODEL = "nvidia/parakeet-tdt-0.6b-v3"


class TranscriptionError(RuntimeError):
    """Raised when SIE cannot transcribe a voice note."""


def transcribe_voice_note(
    audio_path: Path,
    client: Any | None = None,
) -> str:
    if not audio_path.is_file():
        raise TranscriptionError(f"Audio file not found: {audio_path}")

    audio_bytes = audio_path.read_bytes()
    if not audio_bytes:
        raise TranscriptionError("Audio file is empty.")

    if client is None:
        api_key = os.environ.get("SIE_API_KEY")
        if not api_key:
            raise TranscriptionError("SIE_API_KEY is not configured.")
        client = SIEClient(
            api_key=api_key,
            base_url="https://api.superlinked.com",
        )

    try:
        result = client.extract(
            SIE_SPEECH_MODEL,
            {"audio": {"data": audio_bytes, "format": "wav"}},
        )
        transcript = result.get("data", {}).get("text", "").strip()
    except Exception as error:
        raise TranscriptionError("SIE speech transcription failed.") from error

    if not transcript:
        raise TranscriptionError("SIE returned an empty transcript.")

    return transcript
