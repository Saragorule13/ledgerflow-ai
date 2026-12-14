"""Document OCR with Docling (SIE "Doc to Markdown" and "OCR").

PDFs go to ``docling``, which reads the text layer and tables of every page.
If that returns almost nothing (a scanned PDF), ``docling:ocr`` is tried.
Images go straight to ``docling:ocr``. Returns ``None`` when SIE is
unavailable, so callers treat OCR as optional evidence.
"""

from pathlib import Path

from infer.adapters.sie_client import (
    ENRICHMENT_PROVISION_TIMEOUT_S,
    model,
    optional_sie,
)
from infer.privacy.media import read_media

MIN_USEFUL_CHARS = 20


def _text_from(result) -> str:
    return ((result or {}).get("data") or {}).get("text", "") or ""


def document_text(path: str | Path, mime_type: str) -> str | None:
    content = read_media(path)

    if mime_type == "application/pdf":
        def read_pdf(sie):
            item = {"document": {"data": content, "format": "pdf"}}
            text = _text_from(sie.extract(model("ocr_document"), item, provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S))
            if len(text.strip()) < MIN_USEFUL_CHARS:
                text = _text_from(sie.extract(model("ocr_image"), item, provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S))
            return text

        text = optional_sie("PDF OCR", read_pdf, None)
    else:
        text = optional_sie(
            "image OCR",
            lambda sie: _text_from(
                sie.extract(model("ocr_image"), {"images": [content]}, provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S)
            ),
            None,
        )

    if text is None or len(text.strip()) < MIN_USEFUL_CHARS:
        return None
    return text
