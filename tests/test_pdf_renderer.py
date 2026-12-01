from pathlib import Path

import pymupdf
import pytest

from infer.adapters.pdf_renderer import render_pdf_pages


def create_test_pdf(path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Demo invoice")
    document.save(path)
    document.close()


def test_renders_all_pdf_pages(tmp_path):
    pdf_path = tmp_path / "invoice.pdf"
    output_dir = tmp_path / "rendered"

    create_test_pdf(pdf_path)

    rendered_pages = render_pdf_pages(
        pdf_path=pdf_path,
        output_dir=output_dir,
    )

    assert len(rendered_pages) == 1
    assert rendered_pages[0].exists()
    assert rendered_pages[0].suffix == ".png"


def test_rejects_missing_pdf(tmp_path):
    with pytest.raises(FileNotFoundError):
        render_pdf_pages(
            pdf_path=tmp_path / "missing.pdf",
            output_dir=tmp_path / "rendered",
        )


def test_rejects_non_pdf_file(tmp_path):
    image_path = tmp_path / "invoice.png"
    image_path.write_bytes(b"not a pdf")

    with pytest.raises(ValueError, match="must be a PDF"):
        render_pdf_pages(
            pdf_path=image_path,
            output_dir=tmp_path / "rendered",
        )