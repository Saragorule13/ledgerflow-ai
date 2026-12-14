from pathlib import Path

import pymupdf

from infer.privacy.media import read_media, write_media


def render_pdf_pages(
    pdf_path: str | Path,
    output_dir: str | Path = "data/media",
    dpi: int = 150,
) -> list[Path]:
    pdf_path = Path(pdf_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    if pdf_path.suffix.lower() not in {".pdf", ".enc"}:
        raise ValueError("The input file must be a PDF.")

    rendered_pages: list[Path] = []

    with pymupdf.open(stream=read_media(pdf_path), filetype="pdf") as document:
        if document.page_count == 0:
            raise ValueError("The PDF contains no pages.")

        for page_number, page in enumerate(document, start=1):
            pixmap = page.get_pixmap(
                dpi=dpi,
                alpha=False,
            )

            output_path = output_dir / f"{pdf_path.stem}-page-{page_number}.png"
            rendered_pages.append(write_media(output_path, pixmap.tobytes("png")))

    return rendered_pages