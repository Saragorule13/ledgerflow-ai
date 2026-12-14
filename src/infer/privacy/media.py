"""Transparent encrypted media storage.

The logical path is the original path; the physical file is ``<path>.enc`` when
encryption is enabled. Adapters call ``read_media`` instead of ``read_bytes``.
"""

import hashlib
import logging
from pathlib import Path

from infer.config import get_settings
from infer.privacy.crypto import decrypt_bytes, encrypt_bytes, encryption_enabled

logger = logging.getLogger(__name__)


def physical_path(path: str | Path) -> Path:
    path = Path(path)
    return path if path.suffix == ".enc" else Path(f"{path}.enc")


def write_media(path: str | Path, data: bytes) -> Path:
    path = Path(path)
    if not encryption_enabled():
        path.write_bytes(data)
        _record(path, data, path)
        return path
    target = physical_path(path)
    target.write_bytes(encrypt_bytes(data, "media", str(path).encode("utf-8")))
    _record(target, data, path)
    return target


def read_media(path: str | Path) -> bytes:
    path = Path(path)
    if path.suffix == ".enc":
        logical = Path(str(path)[:-4])
        return decrypt_bytes(path.read_bytes(), "media", str(logical).encode("utf-8"))
    return path.read_bytes()


def _record(target: Path, data: bytes, logical: Path) -> None:
    try:
        from datetime import UTC, datetime, timedelta

        from infer.database import record_privacy_media

        expires_at = datetime.now(UTC) + timedelta(
            days=get_settings().privacy_media_retention_days
        )
        record_privacy_media(
            str(target),
            hashlib.sha256(data).hexdigest(),
            len(data),
            get_settings().privacy_key_version,
            expires_at,
        )
    except Exception as error:  # noqa: BLE001 - metadata is best effort
        logger.warning("Could not record media retention metadata: %s", type(error).__name__)
