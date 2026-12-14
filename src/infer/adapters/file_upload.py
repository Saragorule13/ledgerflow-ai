from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from infer.privacy.media import write_media
from infer.schemas.invoice import NormalizedInput


class UploadValidationError(ValueError):
    pass


MAX_UPLOAD_BYTES = 10 * 1024 * 1024

ALLOWED_FILES = {
    ".jpg": ("photo", "image/jpeg"),
    ".jpeg": ("photo", "image/jpeg"),
    ".png": ("photo", "image/png"),
    ".pdf": ("pdf", "application/pdf"),
}


def validate_upload(
    filename: str,
    content_type: str,
    content: bytes,
) -> tuple[str, str]:
    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_FILES:
        raise UploadValidationError(
            "Unsupported file type. Use JPG, JPEG, PNG, or PDF."
        )

    if len(content) > MAX_UPLOAD_BYTES:
        raise UploadValidationError("File is larger than the 10 MB limit.")

    source_type, expected_content_type = ALLOWED_FILES[extension]

    if content_type != expected_content_type:
        raise UploadValidationError(
            f"Content type does not match the file extension. "
            f"Expected {expected_content_type}."
        )

    if not content:
        raise UploadValidationError("Uploaded file is empty.")

    return source_type, extension


def store_upload(
    filename: str,
    content_type: str,
    content: bytes,
    media_root: Path = Path("data/media"),
) -> NormalizedInput:
    source_type, extension = validate_upload(
        filename=filename,
        content_type=content_type,
        content=content,
    )

    media_root.mkdir(parents=True, exist_ok=True)

    stored_name = f"{uuid4()}{extension}"
    stored_path = write_media(media_root / stored_name, content)

    return NormalizedInput(
        source_type=source_type,
        filename=Path(filename).name,
        mime_type=content_type,
        storage_path=str(stored_path),
        received_at=datetime.now(UTC),
    )