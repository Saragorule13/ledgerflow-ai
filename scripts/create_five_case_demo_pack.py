"""Create the clearly named five-case LedgerFlow demo pack."""

from __future__ import annotations

import csv
import shutil
from datetime import date
from pathlib import Path

import pymupdf

from create_demo_scenario import build_invoice
from create_missing_2b_invoice import build_invoice as build_missing_invoice
from create_demo_scenario import build_payment_csv


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output" / "demo" / "five_case_demo"
WORK = ROOT / "output" / "demo" / "_five_case_work"


def render_png(pdf_path: Path, png_path: Path) -> None:
    with pymupdf.open(pdf_path) as document:
        pixmap = document[0].get_pixmap(dpi=150, alpha=False)
        pixmap.save(png_path)


def write_csv(path: Path, row: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["transaction_date", "utr", "payer_name", "amount", "narration"])
        writer.writerow(row)


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    invoice_one = WORK / "invoice_one.pdf"
    invoice_two = WORK / "invoice_two.pdf"
    missing_invoice = WORK / "missing_invoice.pdf"

    build_invoice("INV-1206001", invoice_one)
    build_invoice("INV-1206002", invoice_two)
    build_missing_invoice()
    shutil.copy2(ROOT / "output" / "pdf" / "missing_2b_invoice.pdf", missing_invoice)

    # Case 1: clean English PDF.
    shutil.copy2(invoice_one, OUTPUT / "1_Invoice_English.pdf")

    # Case 2: image input with a Hinglish follow-up question.
    render_png(invoice_one, OUTPUT / "2_Invoice_Hinglish.png")

    # Case 3: intentionally messy but correctly matchable payment reference.
    write_csv(
        OUTPUT / "3_Messy_Payment_Matched.csv",
        [
            date.today().isoformat(),
            "UPI-MESSY-1206001",
            "Sharma Traders & Co.",
            "5000.00",
            "part payment for invoice inv-1206001",
        ],
    )

    # Case 4: ambiguous payment; upload both invoice PDFs before this CSV.
    shutil.copy2(invoice_two, OUTPUT / "4_Invoice_Second_For_Clarification.pdf")
    write_csv(
        OUTPUT / "4_Payment_Unclear_Ask_User.csv",
        [
            date.today().isoformat(),
            "UPI-UNCLEAR-1206001",
            "Sharma Traders & Co.",
            "5000.00",
            "payment received",
        ],
    )

    # Case 5: supplier intentionally absent from the mock GSTR-2B catalogue.
    shutil.copy2(missing_invoice, OUTPUT / "5_Missing_Invoice_Rule_Hold.pdf")
    render_png(missing_invoice, OUTPUT / "5_Missing_Invoice_Rule_Hold.png")

    manifest = OUTPUT / "README.md"
    manifest.write_text(
        "# LedgerFlow five-case demo pack\n\n"
        "All files are synthetic fixtures for local demonstration only.\n\n"
        "1. **Invoice English** — upload `1_Invoice_English.pdf`; ask for the total and approval safety.\n"
        "2. **Invoice Hinglish** — upload `2_Invoice_Hinglish.png`; ask `Iska payment pending hai kya?`\n"
        "3. **Messy payment matched** — upload `3_Messy_Payment_Matched.csv` after approving Case 1.\n"
        "4. **Unclear payment** — upload `4_Invoice_Second_For_Clarification.pdf` and Case 1, then upload `4_Payment_Unclear_Ask_User.csv`. The agent must ask which invoice to use.\n"
        "5. **Missing invoice / rule hold** — upload `5_Missing_Invoice_Rule_Hold.pdf`; explain why it is held.\n\n"
        "The pack demonstrates three input formats (PDF, image, CSV), English plus Hinglish, a correct messy match, a clarification request, and a rule-held invoice.\n",
        encoding="utf-8",
    )

    shutil.rmtree(WORK, ignore_errors=True)
    print(f"Created demo pack: {OUTPUT.resolve()}")
    for path in sorted(OUTPUT.iterdir()):
        print(path.name)


if __name__ == "__main__":
    main()
