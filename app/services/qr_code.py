"""Unique Product QR Code generator (Vector SVG + Printable PDF Label) using ReportLab."""
import io
from typing import Any, Dict, Optional

from reportlab.graphics import renderSVG
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A6
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.config import settings


def build_website_qr_url(request_base_url: Optional[str] = None) -> str:
    """Resolve the deployed live website URL for the public KRANTI BEEJ QR code."""
    site = (settings.SITE_URL or "").strip().rstrip("/")
    req_base = (request_base_url or "").strip().rstrip("/")
    if req_base and (not site or "127.0.0.1" in site or "localhost" in site):
        return req_base
    return site or req_base or "http://127.0.0.1:8000"


def build_product_qr_url(product_id: str, request_base_url: Optional[str] = None) -> str:
    """Build a permanent, immutable product detail URL using product_id.
    Remains valid even if product name, price, brand, or slug is edited later.
    """
    base = build_website_qr_url(request_base_url)
    return f"{base}/product/{product_id}"


def generate_qr_svg(url: str, size: int = 260) -> str:
    """Generate a crisp, scannable ISO/IEC 18004 vector QR code SVG string."""
    widget = qr.QrCodeWidget(url, barLevel="M")
    bounds = widget.getBounds()
    w = bounds[2] - bounds[0]
    h = bounds[3] - bounds[1]
    pad = 12
    inner = size - (2 * pad)
    drawing = Drawing(
        size,
        size,
        transform=[inner / w, 0, 0, inner / h, pad, pad],
    )
    drawing.add(widget)
    return renderSVG.drawToString(drawing)


def generate_qr_label_pdf(product: Dict[str, Any], qr_url: str, shop: Dict[str, Any]) -> bytes:
    """Generate a print-ready A6 Product QR Label PDF."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A6,
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
        title=f"QR Label - {product.get('name_en', 'Product')}",
    )

    forest = colors.HexColor("#163829")
    gold = colors.HexColor("#9F711C")
    muted = colors.HexColor("#5B6760")

    styles = getSampleStyleSheet()
    brand_st = ParagraphStyle("QRBrand", parent=styles["Heading2"], alignment=1, textColor=forest, fontSize=14, leading=17)
    sub_st = ParagraphStyle("QRSub", parent=styles["Normal"], alignment=1, textColor=gold, fontSize=8.5, leading=11)
    prod_st = ParagraphStyle("QRProd", parent=styles["Heading3"], alignment=1, textColor=colors.HexColor("#1A211D"), fontSize=11, leading=14)
    meta_st = ParagraphStyle("QRMeta", parent=styles["Normal"], alignment=1, textColor=muted, fontSize=8.5, leading=12)

    widget = qr.QrCodeWidget(qr_url, barLevel="M")
    bounds = widget.getBounds()
    qr_size = 56 * mm
    drawing = Drawing(
        qr_size,
        qr_size,
        transform=[qr_size / (bounds[2] - bounds[0]), 0, 0, qr_size / (bounds[3] - bounds[1]), 0, 0],
    )
    drawing.hAlign = "CENTER"
    drawing.add(widget)

    shop_name = shop.get("brand_name") or "KRANTI BEEJ"
    biz_type = shop.get("business_type") or "Kranti E Fasal Krishi Seva Kendra, Rewa"
    phone = shop.get("contact_number") or "9009397520"

    story = [
        Paragraph(f"<b>{shop_name}</b>", brand_st),
        Paragraph(biz_type, sub_st),
        Spacer(1, 4 * mm),
        drawing,
        Spacer(1, 4 * mm),
        Paragraph(f"<b>{product.get('name_en', '')}</b>", prod_st),
        Paragraph(f"{product.get('brand', '')} • {product.get('unit', '')}", meta_st),
        Spacer(1, 2 * mm),
        Paragraph("Scan QR to view live price, details &amp; order on KRANTI BEEJ", meta_st),
        Paragraph(f"Call / WhatsApp: <b>{phone}</b>", meta_st),
    ]
    doc.build(story)
    return buf.getvalue()
