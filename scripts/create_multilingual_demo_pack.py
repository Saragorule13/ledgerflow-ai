"""Create unique English and Hinglish invoice/payment fixtures for demos."""

from __future__ import annotations

import csv
import argparse
from datetime import date, datetime
from pathlib import Path

import pymupdf
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


ROOT = Path(__file__).resolve().parents[1]
SUPPLIER = "Sharma Traders & Co."
GSTIN = "27AABCU9603R1ZM"
SUBTOTAL = 10000
TAX = 1800
TOTAL = 11800
PARTIAL = "5000.00"


def build_invoice(number: str, path: Path, hinglish: bool) -> None:
    styles = getSampleStyleSheet()
    title = styles["Title"]
    body = styles["BodyText"]
    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )

    labels = {
        "invoice": "INVOICE / BILL" if hinglish else "INVOICE",
        "number": "Bill No." if hinglish else "Invoice Number",
        "date": "Bill Date" if hinglish else "Invoice Date",
        "description": "Varnan" if hinglish else "Description",
        "quantity": "Qty" if hinglish else "Quantity",
        "unit_price": "Rate" if hinglish else "Unit Price",
        "tax": "GST" if hinglish else "Tax",
        "amount": "Rakam" if hinglish else "Amount",
        "subtotal": "Kul Rakam" if hinglish else "Subtotal",
        "total": "Kul Yog" if hinglish else "Total",
    }
    story = [
        Paragraph("DEMO - NOT A REAL TAX INVOICE", title),
        Spacer(1, 5 * mm),
        Table(
            [
                [
                    Paragraph(
                        f"{SUPPLIER.replace('&', '&amp;')}<br/>"
                        "27 Demo Market Road<br/>Pune, Maharashtra 411001<br/>"
                        f"GSTIN: {GSTIN}",
                        body,
                    ),
                    Paragraph(
                        f"{labels['invoice']}<br/><br/>"
                        f"{labels['number']}: {number}<br/>"
                        f"{labels['date']}: {date.today().isoformat()}",
                        body,
                    ),
                ]
            ],
            colWidths=[92 * mm, 82 * mm],
            style=TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            ),
        ),
        Spacer(1, 8 * mm),
        Table(
            [
                [labels["description"], "HSN", labels["quantity"], labels["unit_price"], labels["tax"], labels["amount"]],
                ["Office stationery", "4820", "20", "500.00", "18%", "10,000.00"],
            ],
            colWidths=[65 * mm, 20 * mm, 16 * mm, 25 * mm, 18 * mm, 26 * mm],
            style=TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183B56")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ]
            ),
        ),
        Spacer(1, 8 * mm),
        Table(
            [
                [labels["subtotal"], "INR 10,000.00"],
                ["CGST 9%", "INR 900.00"],
                ["SGST 9%", "INR 900.00"],
                [labels["total"], "INR 11,800.00"],
            ],
            colWidths=[120 * mm, 50 * mm],
            style=TableStyle(
                [
                    ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                    ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold"),
                ]
            ),
        ),
        Spacer(1, 10 * mm),
        Paragraph(
            "Payment note: aadha payment milne par remaining balance bataya jayega."
            if hinglish
            else "Payment note: LedgerFlow will calculate the remaining balance after a part payment.",
            body,
        ),
    ]
    document.build(story)


def render_png(pdf_path: Path, png_path: Path) -> None:
    with pymupdf.open(pdf_path) as document:
        document[0].get_pixmap(dpi=150, alpha=False).save(png_path)


def build_payment(number: str, path: Path, hinglish: bool) -> None:
    narration = f"Invoice {number} ke liye aadha payment" if hinglish else f"Part payment for invoice {number}"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["transaction_date", "utr", "payer_name", "amount", "narration"])
        writer.writerow([date.today().isoformat(), f"UPI-{number.replace('-', '')}-P1", SUPPLIER, PARTIAL, narration])


def build_missing_field_invoice(number: str, path: Path, missing: str) -> None:
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    document = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    gstin_line = "" if missing == "gstin" else f"GSTIN: {GSTIN}<br/>"
    total_value = "" if missing == "total" else "INR 11,800.00"
    story = [
        Paragraph("DEMO - INCOMPLETE INVOICE", styles["Title"]),
        Spacer(1, 5 * mm),
        Table(
            [[
                Paragraph(f"{SUPPLIER.replace('&', '&amp;')}<br/>27 Demo Market Road<br/>Pune, Maharashtra 411001<br/>{gstin_line}", body),
                Paragraph(f"INVOICE<br/><br/>Invoice No: {number}<br/>Invoice Date: {date.today().isoformat()}", body),
            ]],
            colWidths=[92 * mm, 82 * mm],
            style=TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]),
        ),
        Spacer(1, 8 * mm),
        Table(
            [["Description", "HSN", "Qty", "Unit Price", "Tax", "Amount"], ["Office stationery bundle", "4820", "20", "500.00", "18%", "10,000.00"]],
            colWidths=[65 * mm, 20 * mm, 16 * mm, 25 * mm, 18 * mm, 26 * mm],
            style=TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183B56")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]),
        ),
        Spacer(1, 8 * mm),
        Table(
            [["Subtotal", "INR 10,000.00"], ["CGST 9%", "INR 900.00"], ["SGST 9%", "INR 900.00"], ["Total", total_value]],
            colWidths=[120 * mm, 50 * mm],
            style=TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold")]),
        ),
        Spacer(1, 10 * mm),
        Paragraph(f"Synthetic fixture: {missing.upper()} is intentionally missing for LedgerFlow validation.", body),
    ]
    document.build(story)


def build_edge_payment(number: str, path: Path, amount: str, narration: str, utr_suffix: str) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["transaction_date", "utr", "payer_name", "amount", "narration"])
        writer.writerow([date.today().isoformat(), f"UPI-EDGE-{utr_suffix}", SUPPLIER, amount, narration])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stamp", default=datetime.now().strftime("%m%d%H%M%S"))
    args = parser.parse_args()
    if not args.stamp.isdigit():
        raise SystemExit("--stamp must contain digits only")
    output = ROOT / "output" / "demo" / f"sharma_only_{args.stamp}"
    output.mkdir(parents=True, exist_ok=False)
    suffix = args.stamp
    english_number = f"INV-{suffix}-EN"
    hinglish_number = f"INV-{suffix}-HI"

    english_pdf = output / "Invoice_English_Unique.pdf"
    hinglish_pdf = output / "Invoice_Hinglish_Unique.pdf"
    build_invoice(english_number, english_pdf, hinglish=False)
    build_invoice(hinglish_number, hinglish_pdf, hinglish=True)
    render_png(english_pdf, output / "Invoice_English_Unique.png")
    render_png(hinglish_pdf, output / "Invoice_Hinglish_Unique.png")
    build_payment(english_number, output / "Payment_English_Unique.csv", hinglish=False)
    build_payment(hinglish_number, output / "Payment_Hinglish_Unique.csv", hinglish=True)

    build_missing_field_invoice(english_number.replace("-EN", "-MISSING-GSTIN"), output / "Invoice_Missing_GSTIN.pdf", "gstin")
    build_missing_field_invoice(hinglish_number.replace("-HI", "-MISSING-TOTAL"), output / "Invoice_Missing_Total.pdf", "total")
    build_edge_payment("INV-9999999", output / "Payment_Unmatched_Wrong_Invoice.csv", "5000.00", "part payment for invoice INV-9999999", "UNMATCHED")
    build_edge_payment(english_number, output / "Payment_Overpayment.csv", "15000.00", f"payment for invoice {english_number}", "OVERPAY")
    build_edge_payment(english_number, output / "Payment_Ambiguous_No_Reference.csv", "5000.00", "payment received", "AMBIGUOUS")

    (output / "README.md").write_text(
        f"# Multilingual LedgerFlow demo\n\n"
        f"English invoice: `{english_number}` and `Payment_English_Unique.csv`.\n"
        f"Hinglish invoice: `{hinglish_number}` and `Payment_Hinglish_Unique.csv`.\n\n"
        "Each normal payment is a INR 5,000 partial payment against an INR 11,800 invoice.\n\n"
        "Edge cases: `Invoice_Missing_GSTIN.pdf`, `Invoice_Missing_Total.pdf`, `Payment_Unmatched_Wrong_Invoice.csv`, `Payment_Overpayment.csv`, and `Payment_Ambiguous_No_Reference.csv`.\n",
        encoding="utf-8",
    )
    print(f"Created: {output.resolve()}")
    print(f"English invoice number: {english_number}")
    print(f"Hinglish invoice number: {hinglish_number}")


if __name__ == "__main__":
    main()
