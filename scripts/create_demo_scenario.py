"""Create a fresh demo invoice PDF and a matching partial-payment CSV.

The stock fixture (output/pdf/fake_invoice_demo.pdf) is always DEMO-001,
which the duplicate check now holds and the ledger refuses to post twice.
This script gives every rehearsal a new invoice number so the full
upload -> approve -> partial payment -> reminder flow can run end to end.

    python scripts/create_demo_scenario.py            # INV-<MMDDHHMM>
    python scripts/create_demo_scenario.py --number INV-1042

The invoice uses the seeded party, a GSTIN in the mock GSTR-2B list, and
HSN 4820 at 18%, so every validation rule passes and the run lands in
Needs approval. Totals: 20 x 500.00 = 10,000.00 + 18% GST = 11,800.00.
"""

import argparse
import csv
from datetime import date, datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUTPUT_DIR = Path("output/demo")
SUPPLIER = "Sharma Traders & Co."
GSTIN = "27AAAAA0000A1Z5"
QUANTITY = 20
UNIT_PRICE = 500
TAX_RATE = 18
PARTIAL_PAYMENT = "5000.00"


def build_invoice(number: str, path: Path) -> None:
    subtotal = QUANTITY * UNIT_PRICE
    tax = subtotal * TAX_RATE // 100
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    document = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    story = [
        Paragraph("DEMO - NOT A REAL TAX INVOICE", styles["Title"]),
        Spacer(1, 5 * mm),
        Table(
            [
                [
                    Paragraph(f"{SUPPLIER.replace('&', '&amp;')}<br/>27 Demo Market Road<br/>Pune, Maharashtra 411001<br/>GSTIN: {GSTIN}", body),
                    Paragraph(f"INVOICE<br/><br/>Invoice No: {number}<br/>Invoice Date: {date.today().isoformat()}", body),
                ]
            ],
            colWidths=[92 * mm, 82 * mm],
            style=TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]),
        ),
        Spacer(1, 8 * mm),
        Table(
            [
                ["Description", "HSN", "Qty", "Unit Price", "Tax", "Amount"],
                ["Office stationery bundle", "4820", str(QUANTITY), f"{UNIT_PRICE:,.2f}", f"{TAX_RATE}%", f"{subtotal:,.2f}"],
            ],
            colWidths=[65 * mm, 20 * mm, 16 * mm, 25 * mm, 18 * mm, 26 * mm],
            style=TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183B56")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]),
        ),
        Spacer(1, 8 * mm),
        Table(
            [
                ["Subtotal", f"INR {subtotal:,.2f}"],
                ["CGST 9%", f"INR {tax / 2:,.2f}"],
                ["SGST 9%", f"INR {tax / 2:,.2f}"],
                ["Total", f"INR {subtotal + tax:,.2f}"],
            ],
            colWidths=[120 * mm, 50 * mm],
            style=TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold")]),
        ),
        Spacer(1, 10 * mm),
        Paragraph("Synthetic invoice for LedgerFlow demos only.", body),
    ]
    document.build(story)


def build_payment_csv(number: str, path: Path) -> None:
    utr = f"UPI-{number.replace('INV-', '')}-P1"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["transaction_date", "utr", "payer_name", "amount", "narration"])
        writer.writerow([date.today().isoformat(), utr, SUPPLIER, PARTIAL_PAYMENT, f"Part payment for invoice {number}"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--number", default=f"INV-{datetime.now():%m%d%H%M}", help="Invoice number, e.g. INV-1042")
    number = parser.parse_args().number.upper()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = OUTPUT_DIR / f"{number}.pdf"
    csv_path = OUTPUT_DIR / f"{number}_partial_payment.csv"
    build_invoice(number, pdf_path)
    build_payment_csv(number, csv_path)
    print(f"Invoice: {pdf_path.resolve()}")
    print(f"Payment: {csv_path.resolve()} (INR {PARTIAL_PAYMENT} of 11,800.00)")


if __name__ == "__main__":
    main()
