"""Create a fresh five-case LedgerFlow demo pack that cannot clash with earlier runs.

Every invoice number and UTR is derived from a timestamp stamp, so the
duplicate-invoice rule never fires on a rerun and payments never collide.

    python scripts/create_fresh_demo_pack.py              # stamp = MMDDHHMM now
    python scripts/create_fresh_demo_pack.py --stamp 12091530

Cases (three input formats: PDF, PNG photo, CSV; two languages: English, Hinglish):
  1. English PDF invoice from Patil Paper Mart: every rule passes, approve it.
  2. Photo (PNG) invoice from Patil Paper Mart, asked about in Hinglish.
  3. Messy payment CSV: misspelt payer, lowercase reference buried in the
     narration, still matched exactly to invoice 1 (partial payment).
  4. Unclear payment CSV: Patil pays with no reference while two Patil
     invoices are open, so the agent asks which invoice instead of guessing.
  5. Joshi Packaging PDF: known vendor, valid GSTIN, but absent from the mock
     GSTR-2B list, so the gstr_2b_presence rule holds it.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pymupdf
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]

# Demo parties seeded in src/infer/seed.py. Patil's GSTIN is in the mock GSTR-2B
# list (src/infer/rules/gst_rules.py); Joshi's is valid but deliberately absent.
PATIL = ("Patil Paper Mart", "27AAJFP4821K1Z9", "42 Laxmi Road, Pune, Maharashtra 411030")
JOSHI = ("Joshi Packaging", "27AAEFJ2058P1Z6", "7 MIDC Bhosari, Pune, Maharashtra 411026")
TAX_RATE = Decimal("18")


@dataclass
class Invoice:
    number: str
    supplier: tuple[str, str, str]
    quantity: int
    unit_price: Decimal
    issued: date

    @property
    def subtotal(self) -> Decimal:
        return self.unit_price * self.quantity

    @property
    def tax(self) -> Decimal:
        return (self.subtotal * TAX_RATE / 100).quantize(Decimal("0.01"))

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.tax


def inr(value: Decimal) -> str:
    return f"INR {value:,.2f}"


def build_pdf(invoice: Invoice, path: Path) -> None:
    name, gstin, address = invoice.supplier
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    half_tax = invoice.tax / 2
    story = [
        Paragraph("DEMO - NOT A REAL TAX INVOICE", styles["Title"]),
        Spacer(1, 5 * mm),
        Table(
            [[
                Paragraph(f"{name.replace('&', '&amp;')}<br/>{address}<br/>GSTIN: {gstin}", body),
                Paragraph(
                    f"TAX INVOICE<br/><br/>Invoice No: {invoice.number}<br/>"
                    f"Invoice Date: {invoice.issued.isoformat()}<br/>"
                    f"Due Date: {(invoice.issued + timedelta(days=15)).isoformat()}",
                    body,
                ),
            ]],
            colWidths=[92 * mm, 82 * mm],
            style=TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]),
        ),
        Spacer(1, 4 * mm),
        Paragraph("Bill to: Ramesh Stationery Mart, Pune", body),
        Spacer(1, 6 * mm),
        Table(
            [
                ["Description", "HSN", "Qty", "Unit Price", "Tax", "Amount"],
                [
                    "Office stationery bundle",
                    "4820",
                    str(invoice.quantity),
                    f"{invoice.unit_price:,.2f}",
                    f"{TAX_RATE}%",
                    f"{invoice.subtotal:,.2f}",
                ],
            ],
            colWidths=[65 * mm, 20 * mm, 16 * mm, 25 * mm, 18 * mm, 26 * mm],
            style=TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183B56")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
            ]),
        ),
        Spacer(1, 8 * mm),
        Table(
            [
                ["Subtotal", inr(invoice.subtotal)],
                ["CGST 9%", inr(half_tax)],
                ["SGST 9%", inr(half_tax)],
                ["Total", inr(invoice.total)],
            ],
            colWidths=[120 * mm, 50 * mm],
            style=TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold")]),
        ),
        Spacer(1, 10 * mm),
        Paragraph("Synthetic invoice for LedgerFlow demos only.", body),
    ]
    SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm
    ).build(story)


def render_png(pdf_path: Path, png_path: Path) -> None:
    with pymupdf.open(pdf_path) as document:
        document[0].get_pixmap(dpi=150, alpha=False).save(png_path)


def write_payment_csv(path: Path, utr: str, payer: str, amount: Decimal, narration: str) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["transaction_date", "utr", "payer_name", "amount", "narration"])
        writer.writerow([date.today().isoformat(), utr, payer, f"{amount:.2f}", narration])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stamp", default=f"{datetime.now():%m%d%H%M}", help="Digits used in every number")
    stamp = parser.parse_args().stamp
    if not stamp.isdigit():
        raise SystemExit("--stamp must be digits only.")

    out = ROOT / "output" / "demo" / f"fresh_demo_{stamp}"
    out.mkdir(parents=True, exist_ok=False)
    today = date.today()

    # One hyphen per number keeps them matchable by the reference pattern
    # [A-Z][A-Z0-9]+-\d+ in src/infer/rules/payment_matching.py.
    english = Invoice(f"PPM-{stamp}1", PATIL, 20, Decimal("500.00"), today)
    photo = Invoice(f"PPM-{stamp}2", PATIL, 12, Decimal("750.00"), today)
    held = Invoice(f"JP-{stamp}3", JOSHI, 8, Decimal("400.00"), today)

    build_pdf(english, out / "1_English_Invoice.pdf")

    photo_pdf = out / "_photo_source.pdf"
    build_pdf(photo, photo_pdf)
    render_png(photo_pdf, out / "2_Hinglish_Invoice_Photo.png")
    photo_pdf.unlink()

    messy_amount = Decimal("5000.00")
    write_payment_csv(
        out / "3_Messy_Payment_Matched.csv",
        utr=f"UPI/41{stamp}01",
        payer="PATIL PAPR MART",
        amount=messy_amount,
        narration=f"pymt agnst bill no.{english.number.lower()} /part thx",
    )

    unclear_amount = Decimal("4000.00")
    write_payment_csv(
        out / "4_Unclear_Payment_Ask.csv",
        utr=f"UPI/41{stamp}02",
        payer=PATIL[0],
        amount=unclear_amount,
        narration="payment received",
    )

    build_pdf(held, out / "5_Rule_Hold_Invoice.pdf")

    remaining = english.total - messy_amount
    (out / "README.md").write_text(
        f"""# LedgerFlow fresh demo pack ({stamp})

Synthetic fixtures only. Every number below is new, so the duplicate rule will not fire.

| File | Format | Number / UTR | Party | Total |
|---|---|---|---|---|
| 1_English_Invoice.pdf | PDF | {english.number} | {PATIL[0]} | {inr(english.total)} |
| 2_Hinglish_Invoice_Photo.png | Photo | {photo.number} | {PATIL[0]} | {inr(photo.total)} |
| 3_Messy_Payment_Matched.csv | CSV | UPI/41{stamp}01 | "PATIL PAPR MART" | {inr(messy_amount)} |
| 4_Unclear_Payment_Ask.csv | CSV | UPI/41{stamp}02 | {PATIL[0]} | {inr(unclear_amount)} |
| 5_Rule_Hold_Invoice.pdf | PDF | {held.number} | {JOSHI[0]} | {inr(held.total)} |

Run these in order in the WhatsApp Simulator. The order matters: case 4 needs both Patil invoices open.

1. **Clean English invoice.** Upload `1_English_Invoice.pdf`. All checks pass and it waits for approval.
   Ask: `What is the total and is it safe to approve?` Then approve it.
2. **Photo invoice, Hinglish.** Upload `2_Hinglish_Invoice_Photo.png`. Approve it.
   Ask: `Iska payment pending hai kya?` The reply is in Hinglish.
3. **Messy reference matched.** Upload `3_Messy_Payment_Matched.csv`. The payer is misspelt and the
   reference is lowercase inside `pymt agnst bill no.{english.number.lower()} /part thx`, yet it matches
   {english.number} exactly as a partial payment: {inr(remaining)} remaining.
4. **Unclear, so it asks.** Upload `4_Unclear_Payment_Ask.csv`. No reference, and two Patil invoices
   are open, so the agent marks it *needs clarification* and asks which invoice it pays.
5. **Held by a rule.** Upload `5_Rule_Hold_Invoice.pdf`. Joshi Packaging is a known vendor with a valid
   GSTIN, but the GSTIN is not in the mock GSTR-2B list, so `gstr_2b_presence` holds it.
   Ask: `Yeh invoice kyun roka gaya hai?`

**Final output and messages.**
- Type `Send payment reminder for {english.number}` and approve: reminder for {inr(remaining)}.
- Type `Export to TallyPrime` for {english.number}: the purchase voucher file arrives in the chat.
- Open **Audit Trail** to show every decision with its reason.
""",
        encoding="utf-8",
    )

    print(f"Created demo pack: {out}")
    for path in sorted(out.iterdir()):
        print(f"  {path.name}")


if __name__ == "__main__":
    main()
