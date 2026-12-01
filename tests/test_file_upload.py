import pytest

from infer.adapters.file_upload import (
    MAX_UPLOAD_BYTES,
    UploadValidationError,
    store_upload,
)


def test_stores_valid_pdf(tmp_path):
    result = store_upload(
        filename="invoice.pdf",
        content_type="application/pdf",
        content=b"fake pdf content",
        media_root=tmp_path,
    )

    assert result.source_type == "pdf"
    assert result.mime_type == "application/pdf"
    assert result.filename == "invoice.pdf"
    assert result.storage_path.endswith(".pdf")


def test_stores_valid_photo(tmp_path):
    result = store_upload(
        filename="invoice.jpg",
        content_type="image/jpeg",
        content=b"fake image content",
        media_root=tmp_path,
    )

    assert result.source_type == "photo"
    assert result.mime_type == "image/jpeg"
    assert result.storage_path.endswith(".jpg")


def test_rejects_unsupported_file_type(tmp_path):
    with pytest.raises(UploadValidationError, match="Unsupported file type"):
        store_upload(
            filename="invoice.exe",
            content_type="application/octet-stream",
            content=b"bad file",
            media_root=tmp_path,
        )


def test_rejects_mismatched_content_type(tmp_path):
    with pytest.raises(UploadValidationError, match="does not match"):
        store_upload(
            filename="invoice.pdf",
            content_type="image/jpeg",
            content=b"wrong type",
            media_root=tmp_path,
        )


def test_rejects_empty_file(tmp_path):
    with pytest.raises(UploadValidationError, match="empty"):
        store_upload(
            filename="invoice.pdf",
            content_type="application/pdf",
            content=b"",
            media_root=tmp_path,
        )


def test_rejects_oversized_file(tmp_path):
    with pytest.raises(UploadValidationError, match="10 MB"):
        store_upload(
            filename="invoice.pdf",
            content_type="application/pdf",
            content=b"x" * (MAX_UPLOAD_BYTES + 1),
            media_root=tmp_path,
        )