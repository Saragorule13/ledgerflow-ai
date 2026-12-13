"""Create a fresh LedgerFlow pack for a completely new company."""

from __future__ import annotations

import argparse
import csv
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
COMPANY = "NovaCraft Electricals Pvt. Ltd."
GSTIN = "27AAXCN6482B1Z7"
ADDRESS = "18 Orion Industrial Estate, Pune, Maharashtra 411019"
TAX_RATE = Decimal("18")


def build_pdf(
    number: str,
    path: Path,
    subtotal: Decimal,
    hinglish: bool = False,
    missing_gstin: bool = False,
    hsn_code: str = "4820",
    item_description: str = "Office stationery bundle",
) -> None:
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    today = date.today()
    tax = (subtotal * TAX_RATE / 100).quantize(Decimal("0.01"))
    total = subtotal + tax
    supplier_line = f"{COMPANY}<br/>{ADDRESS}"
    if not missing_gstin:
        supplier_line += f"<br/>GSTIN: {GSTIN}"
    labels = {
        "invoice": "INVOICE / BILL" if hinglish else "TAX INVOICE",
        "description": "Description / Varnan" if hinglish else "Description",
        "quantity": "Qty / Matra" if hinglish else "Qty",
        "unit": "Unit Price / Dar" if hinglish else "Unit Price",
        "total": "Total / Kul Yog" if hinglish else "Total",
    }
    story = [
        Paragraph("DEMO - NOT A REAL TAX INVOICE", styles["Title"]),
        Spacer(1, 5 * mm),
        Table(
            [[Paragraph(supplier_line, body), Paragraph(
                f"{labels['invoice']}<br/><br/>Invoice No: {number}<br/>"
                f"Invoice Date: {today.isoformat()}<br/>Due Date: {(today + timedelta(days=15)).isoformat()}", body
            )]],
            colWidths=[92 * mm, 82 * mm],
            style=TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]),
        ),
        Spacer(1, 6 * mm),
        Paragraph("Bill to: Meridian Office Systems, Pune", body),
        Spacer(1, 6 * mm),
        Table(
            [[labels["description"], "HSN", labels["quantity"], labels["unit"], "Tax", "Amount"],
             [item_description, hsn_code, "2", f"{subtotal / 2:,.2f}", "18%", f"{subtotal:,.2f}"]],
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
            [["Subtotal", f"INR {subtotal:,.2f}"], ["CGST 9%", f"INR {tax / 2:,.2f}"],
             ["SGST 9%", f"INR {tax / 2:,.2f}"], [labels["total"], f"INR {total:,.2f}"]],
            colWidths=[120 * mm, 50 * mm],
            style=TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold")]),
        ),
        Spacer(1, 10 * mm),
        Paragraph("Synthetic invoice for LedgerFlow demos only.", body),
    ]
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm).build(story)


def render_png(pdf: Path, png: Path) -> None:
    with pymupdf.open(pdf) as document:
        document[0].get_pixmap(dpi=150, alpha=False).save(png)


def payment(path: Path, utr: str, payer: str, amount: str, narration: str) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["transaction_date", "utr", "payer_name", "amount", "narration"])
        writer.writerow([date.today().isoformat(), utr, payer, amount, narration])


def main() -> None:
    global COMPANY, GSTIN
    parser = argparse.ArgumentParser()
    parser.add_argument("--stamp", default=f"{datetime.now():%m%d%H%M}")
    parser.add_argument("--company", default=COMPANY)
    parser.add_argument("--gstin", default=GSTIN)
    parser.add_argument("--prefix", default="NCE")
    parser.add_argument("--hsn", default="4820")
    parser.add_argument("--description", default="Office stationery bundle")
    args = parser.parse_args()
    if not args.stamp.isdigit():
        raise SystemExit("--stamp must contain digits only")
    COMPANY = args.company
    GSTIN = args.gstin.upper()
    out = ROOT / "output" / "demo" / f"new_company_{args.stamp}"
    out.mkdir(parents=True, exist_ok=False)
    invoice_1 = f"{args.prefix}-{args.stamp}01"
    invoice_2 = f"{args.prefix}-{args.stamp}02"
    held_invoice = f"{args.prefix}-{args.stamp}03"
    build_pdf(invoice_1, out / "1_NewVendor_English_Invoice.pdf", Decimal("12000.00"), hsn_code=args.hsn, item_description=args.description)
    photo_source = out / "_photo_source.pdf"
    build_pdf(invoice_2, photo_source, Decimal("9000.00"), hinglish=True, hsn_code=args.hsn, item_description=args.description)
    render_png(photo_source, out / "2_NewVendor_Hinglish_Invoice.png")
    photo_source.unlink()
    payment(out / "3_NewVendor_Messy_Payment.csv", f"UPI/{args.prefix}{args.stamp}01", COMPANY.upper()[:18], "6000.00", f"part pay against bill {invoice_1.lower()}")
    payment(out / "4_NewVendor_Unclear_Payment.csv", f"UPI/{args.prefix}{args.stamp}02", COMPANY, "2500.00", "payment received")
    build_pdf(held_invoice, out / "5_NewVendor_Missing_GSTIN.pdf", Decimal("7000.00"), missing_gstin=True, hsn_code=args.hsn, item_description=args.description)
    (out / "README.md").write_text(
        f"""# New company demo pack\n\nCompany: **{COMPANY}**\nGSTIN: **{GSTIN}**\n\nThis is a completely new supplier, so the first invoice may be held for vendor verification until the company is registered in LedgerFlow.\n\n| File | Purpose | Identifier | Amount |\n|---|---|---|---:|\n| 1_NovaCraft_English_Invoice.pdf | New supplier invoice | {invoice_1} | INR 14,160.00 |\n| 2_NovaCraft_Hinglish_Invoice.png | Photo and Hinglish case | {invoice_2} | INR 10,620.00 |\n| 3_NovaCraft_Messy_Payment.csv | Messy payer and reference | UPI/NCE{args.stamp}01 | INR 6,000.00 |\n| 4_NovaCraft_Unclear_Payment.csv | No invoice reference | UPI/NCE{args.stamp}02 | INR 2,500.00 |\n| 5_NovaCraft_Missing_GSTIN.pdf | Rule-hold case | {held_invoice} | INR 8,260.00 |\n\nUpload the files in order. Ask `What is the issue?` on the missing-GSTIN invoice and `NovaCraft ka payment pending hai?` after the payment CSV.\n""",
        encoding="utf-8",
    )
    readme_path = out / "README.md"
    readme_path.write_text(
        readme_path.read_text(encoding="utf-8")
        .replace("NovaCraft", "NewVendor")
        .replace("NCE", args.prefix)
        .replace("NewVendor ka payment pending hai?", f"{COMPANY} ka payment pending hai?"),
        encoding="utf-8",
    )
    print(f"Created demo pack: {out}")
    for item in sorted(out.iterdir()):
        print(f"  {item.name}")


if __name__ == "__main__":
    main()
