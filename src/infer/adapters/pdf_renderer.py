from pathlib import Path

import pymupdf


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

    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("The input file must be a PDF.")

    rendered_pages: list[Path] = []

    with pymupdf.open(pdf_path) as document:
        if document.page_count == 0:
            raise ValueError("The PDF contains no pages.")

        for page_number, page in enumerate(document, start=1):
            pixmap = page.get_pixmap(
                dpi=dpi,
                alpha=False,
            )

            output_path = (
                output_dir
                / f"{pdf_path.stem}-page-{page_number}.png"
            )

            pixmap.save(output_path)
            rendered_pages.append(output_path)

    return rendered_pages