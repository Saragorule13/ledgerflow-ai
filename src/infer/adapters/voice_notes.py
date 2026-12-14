import shutil
import subprocess
from pathlib import Path

from infer.privacy.media import read_media, write_media


class VoiceNoteError(RuntimeError):
    """Raised when a voice note cannot be normalized for transcription."""


SUPPORTED_VOICE_EXTENSIONS = {".ogg", ".opus", ".wav", ".mp3", ".m4a"}


def normalize_voice_note(source: Path, destination_dir: Path) -> Path:
    if not source.is_file():
        raise VoiceNoteError(f"Voice note not found: {source}")
    if source.suffix.lower() == ".enc":
        original_suffix = Path(str(source)[:-4]).suffix.lower()
        destination_dir.mkdir(parents=True, exist_ok=True)
        plain_source = destination_dir / f"{source.stem}-source{original_suffix}"
        plain_source.write_bytes(read_media(source))
        source = plain_source
    if source.suffix.lower() not in SUPPORTED_VOICE_EXTENSIONS:
        raise VoiceNoteError(f"Unsupported voice format: {source.suffix}")

    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"{source.stem}.wav"

    if source.suffix.lower() == ".wav":
        shutil.copy2(source, destination)
    else:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise VoiceNoteError("ffmpeg is required to convert voice notes to WAV.")

        try:
            subprocess.run(
                [ffmpeg, "-y", "-i", str(source), str(destination)],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise VoiceNoteError("Could not convert voice note to WAV.") from error

    sealed = write_media(destination, destination.read_bytes())
    if sealed != destination:
        destination.unlink(missing_ok=True)
    return sealed
