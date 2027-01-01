"""Professional PDF Invoice generator for confirmed KRANTI BEEJ orders using ReportLab."""
import io
from datetime import datetime
from typing import Any, Dict

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

CONFIRMED_STATUSES = {"accepted", "packed", "dispatched", "delivered"}


def generate_order_invoice_pdf(order: Dict[str, Any], shop: Dict[str, Any]) -> bytes:
    """Build a clean, print-ready A4 PDF invoice for a confirmed order."""
    if order.get("status") not in CONFIRMED_STATUSES:
        raise ValueError("Final PDF invoice can only be generated for confirmed orders.")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice INV-{order.get('order_code', '')}",
    )

    forest = colors.HexColor("#163829")
    gold = colors.HexColor("#B88628")
    cream = colors.HexColor("#FAF7F0")
    muted = colors.HexColor("#5B6760")

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "KBTitle", parent=styles["Heading1"], fontSize=20, textColor=colors.white, leading=24
    )
    sub_style = ParagraphStyle(
        "KBSub", parent=styles["Normal"], fontSize=9.5, textColor=colors.HexColor("#F6DCA2"), leading=13
    )
    normal = ParagraphStyle("KBNorm", parent=styles["Normal"], fontSize=9.5, leading=14, textColor=colors.HexColor("#1A211D"))
    bold = ParagraphStyle("KBBold", parent=normal, fontName="Helvetica-Bold")
    small = ParagraphStyle("KBSmall", parent=normal, fontSize=8.5, textColor=muted)

    story = []

    # Header Banner
    shop_name = shop.get("brand_name") or "KRANTI BEEJ"
    biz_type = shop.get("business_type") or "Kranti E Fasal Krishi Seva Kendra"
    proprietor = shop.get("proprietor") or "Sachin Singh"
    phone = shop.get("contact_number") or "9009397520"
    addr_en = shop.get("address_en") or "Beeda Semaria Road, Next to J.J. Convent School, District Rewa, Madhya Pradesh"

    inv_no = f"INV-{order.get('order_code', '')}"
    inv_date = datetime.now().strftime("%d %b %Y")
    created_raw = order.get("created_at", "")
    if created_raw:
        try:
            inv_date = datetime.fromisoformat(created_raw.replace("Z", "+00:00")).strftime("%d %b %Y")
        except Exception:
            pass

    header_tbl = Table(
        [
            [
                Paragraph(f"<b>{shop_name}</b><br/><font size='10'>{biz_type}</font>", title_style),
                Paragraph(
                    f"<b>TAX / RETAIL INVOICE</b><br/>Invoice No: {inv_no}<br/>Order ID: {order.get('order_code', '')}<br/>Date: {inv_date}",
                    ParagraphStyle("KBInvMeta", parent=sub_style, alignment=2, textColor=colors.white),
                ),
            ]
        ],
        colWidths=[110 * mm, 64 * mm],
    )
    header_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), forest),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("TOPPADDING", (0, 0), (-1, -1), 14),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
                ("LINEBELOW", (0, 0), (-1, 0), 3, gold),
            ]
        )
    )
    story.append(header_tbl)
    story.append(Spacer(1, 8 * mm))

    # Seller & Customer Info Grid
    info_tbl = Table(
        [
            [
                Paragraph(
                    f"<b>Sold By:</b><br/>{shop_name} ({biz_type})<br/>Proprietor: {proprietor}<br/>{addr_en}<br/>Phone / WhatsApp: {phone}",
                    normal,
                ),
                Paragraph(
                    f"<b>Billed To:</b><br/>{order.get('customer_name', '')}<br/>Phone: {order.get('customer_phone', '')}<br/>"
                    f"{order.get('delivery_address', '')}<br/>Order Status: <b>{str(order.get('status', '')).upper()}</b>",
                    normal,
                ),
            ]
        ],
        colWidths=[87 * mm, 87 * mm],
    )
    info_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), cream),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#D5CBB8")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E6DFD1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(info_tbl)
    story.append(Spacer(1, 8 * mm))

    # Line Items Table
    rows = [["#", "Product Name", "Unit", "Qty", "Rate (INR)", "Amount (INR)"]]
    total = 0.0
    for idx, item in enumerate(order.get("items", []), start=1):
        qty = int(item.get("quantity", 1))
        rate = float(item.get("unit_price", 0))
        amt = float(item.get("line_total", round(qty * rate, 2)))
        total += amt
        rows.append(
            [
                str(idx),
                Paragraph(str(item.get("name_en", "")), normal),
                str(item.get("unit", "")),
                str(qty),
                f"Rs. {rate:,.2f}",
                f"Rs. {amt:,.2f}",
            ]
        )

    rows.append(["", "", "", "", Paragraph("<b>Grand Total</b>", bold), Paragraph(f"<b>Rs. {total:,.2f}</b>", bold)])

    items_tbl = Table(rows, colWidths=[10 * mm, 74 * mm, 24 * mm, 14 * mm, 26 * mm, 26 * mm])
    items_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), forest),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (3, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -2), 0.4, colors.HexColor("#DCD3C2")),
                ("LINEABOVE", (0, -1), (-1, -1), 1.2, forest),
                ("BACKGROUND", (0, -1), (-1, -1), cream),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(items_tbl)
    story.append(Spacer(1, 10 * mm))

    story.append(Paragraph("<b>Payment &amp; Terms:</b>", bold))
    story.append(
        Paragraph(
            f"Payment Mode: {order.get('payment_method', 'Store Pickup / Confirmed Arrangement')}. "
            "Please verify product seals, batch numbers, and official manufacturer usage instructions before field application. "
            "Thank you for trusting KRANTI BEEJ — Kranti E Fasal Krishi Seva Kendra, Rewa.",
            small,
        )
    )

    doc.build(story)
    return buf.getvalue()
