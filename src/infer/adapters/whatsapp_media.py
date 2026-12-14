import json
import urllib.request
from pathlib import Path

from infer.privacy.media import write_media


class WhatsAppMediaError(RuntimeError):
    """Raised when Meta media metadata or bytes cannot be downloaded."""


def download_meta_media(
    media_id: str,
    access_token: str,
    destination: Path,
    graph_api_version: str = "v24.0",
) -> Path:
    metadata_request = urllib.request.Request(
        f"https://graph.facebook.com/{graph_api_version}/{media_id}",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    try:
        with urllib.request.urlopen(metadata_request, timeout=20) as response:
            metadata = json.loads(response.read().decode("utf-8"))
        media_url = metadata["url"]
    except (OSError, KeyError, json.JSONDecodeError) as error:
        raise WhatsAppMediaError("Could not retrieve WhatsApp media URL.") from error

    media_request = urllib.request.Request(
        media_url,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    try:
        with urllib.request.urlopen(media_request, timeout=60) as response:
            content = response.read()
    except OSError as error:
        raise WhatsAppMediaError("Could not download WhatsApp media bytes.") from error

    destination.parent.mkdir(parents=True, exist_ok=True)
    return write_media(destination, content)
