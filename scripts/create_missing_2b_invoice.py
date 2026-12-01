from pathlib import Path

import pymupdf
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


PDF_OUTPUT = Path("output/pdf/missing_2b_invoice.pdf")
PNG_OUTPUT = Path("output/pdf/missing_2b_invoice.png")


def build_invoice() -> None:
    PDF_OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    document = SimpleDocTemplate(
        str(PDF_OUTPUT),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )

    styles = getSampleStyleSheet()
    title = styles["Title"]
    title.textColor = colors.HexColor("#183B56")
    body = styles["BodyText"]

    story = [
        Paragraph("DEMO - NOT A REAL TAX INVOICE", title),
        Spacer(1, 5 * mm),
    ]

    header = Table(
        [
            [
                Paragraph(
                    "Demo Supplies Ltd.<br/>"
                    "99 Test Industrial Estate<br/>"
                    "Pune, Maharashtra 411001<br/>"
                    "GSTIN: 27BBBBB0000B1Z5",
                    body,
                ),
                Paragraph(
                    "INVOICE<br/><br/>"
                    "Invoice No: DEMO-2B-001<br/>"
                    "Invoice Date: 2026-12-01<br/>"
                    "Due Date: 2026-12-15",
                    body,
                ),
            ]
        ],
        colWidths=[92 * mm, 82 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#B7C9D6")),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D8E2E8")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F7FA")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(header)
    story.append(Spacer(1, 8 * mm))

    items = [
        ["Description", "HSN", "Qty", "Unit Price", "Tax", "Amount"],
        ["Office stationery bundle", "4820", "2", "500.00", "18%", "1,000.00"],
    ]
    item_table = Table(
        items,
        colWidths=[65 * mm, 20 * mm, 16 * mm, 25 * mm, 18 * mm, 26 * mm],
    )
    item_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183B56")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B7C9D6")),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([item_table, Spacer(1, 8 * mm)])

    totals = Table(
        [
            ["Subtotal", "INR 1,000.00"],
            ["CGST 9%", "INR 90.00"],
            ["SGST 9%", "INR 90.00"],
            ["Total", "INR 1,180.00"],
        ],
        colWidths=[120 * mm, 50 * mm],
    )
    totals.setStyle(
        TableStyle(
            [
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEABOVE", (0, 3), (-1, 3), 1, colors.HexColor("#183B56")),
                ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold"),
            ]
        )
    )
    story.extend([totals, Spacer(1, 12 * mm)])
    story.append(Paragraph("Synthetic fixture: supplier is absent from mock GSTR-2B.", body))

    document.build(story)

    with pymupdf.open(PDF_OUTPUT) as pdf:
        page = pdf[0]
        pixmap = page.get_pixmap(dpi=150, alpha=False)
        pixmap.save(PNG_OUTPUT)

    print(PDF_OUTPUT.resolve())
    print(PNG_OUTPUT.resolve())


if __name__ == "__main__":
    build_invoice()
