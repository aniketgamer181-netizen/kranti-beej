"""Order requests, order tracking, customer order history, and wishlist routes."""
import secrets
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.database import db_manager, utc_now_iso
from app.models import OrderCreateRequest
from app.security import get_current_user, get_optional_user
from app.services.invoice import CONFIRMED_STATUSES, generate_order_invoice_pdf
from app.services.whatsapp import notify_shopkeeper_new_order

router = APIRouter(prefix="/api", tags=["orders"])


def _generate_order_code() -> str:
    return f"KB-{secrets.token_hex(3).upper()}"


@router.post("/orders", status_code=status.HTTP_201_CREATED)
async def create_order_request(
    payload: OrderCreateRequest,
    current_user: Optional[dict] = Depends(get_optional_user),
):
    """Create an Order Request. Never marked confirmed until shopkeeper accepts it."""
    prod_col = db_manager.db["products"]
    order_items = []
    subtotal = 0.0
    has_demo_items = False

    for item in payload.items:
        prod = await prod_col.find_one({"_id": item.product_id, "is_active": True})
        if not prod:
            raise HTTPException(status_code=400, detail=f"Product {item.product_id} is unavailable.")
        price = float(prod.get("price", 0))
        disc = float(prod.get("discount_percent", 0))
        unit_price = round(price * (1 - disc / 100.0), 2) if price > 0 and disc > 0 else price
        line_total = round(unit_price * item.quantity, 2)
        subtotal += line_total
        if prod.get("is_demo"):
            has_demo_items = True
        order_items.append(
            {
                "product_id": prod["_id"],
                "slug": prod.get("slug", ""),
                "name_en": prod.get("name_en", ""),
                "name_hi": prod.get("name_hi", ""),
                "unit": prod.get("unit", ""),
                "unit_price": unit_price,
                "quantity": item.quantity,
                "line_total": line_total,
                "is_demo": bool(prod.get("is_demo", False)),
            }
        )

    order_code = _generate_order_code()
    now = utc_now_iso()
    order_doc = {
        "_id": order_code,
        "order_code": order_code,
        "user_id": current_user["sub"] if current_user else None,
        "customer_name": payload.customer_name.strip(),
        "customer_phone": payload.customer_phone.strip(),
        "customer_email": (payload.customer_email or "").strip().lower(),
        "delivery_address": payload.delivery_address.strip(),
        "fulfillment_type": payload.fulfillment_type,
        "notes": payload.notes.strip(),
        "items": order_items,
        "subtotal": round(subtotal, 2),
        "has_demo_items": has_demo_items,
        "payment_method": "Pay on Confirmation / Store Pickup (No online gateway)",
        "status": "pending_acceptance",
        "stock_deducted": False,
        "status_history": [
            {
                "status": "pending_acceptance",
                "note": "Order request submitted by customer. Awaiting shopkeeper review and acceptance.",
                "timestamp": now,
            }
        ],
        "created_at": now,
        "updated_at": now,
    }
    await db_manager.db["orders"].insert_one(order_doc)
    shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
    whatsapp_notif = await notify_shopkeeper_new_order(
        order_doc, shop_whatsapp=shop.get("whatsapp_number", "919009397520")
    )
    return {
        "order": order_doc,
        "whatsapp_notification": whatsapp_notif,
        "notice_en": "Your order request has been received. Please note: your order is NOT confirmed until Kranti E Fasal Krishi Seva Kendra reviews and accepts it.",
        "notice_hi": "आपका ऑर्डर अनुरोध प्राप्त हो गया है। कृपया ध्यान दें: दुकानदार द्वारा समीक्षा और स्वीकृति के बाद ही ऑर्डर कन्फर्म माना जाएगा।",
    }


@router.get("/orders/{order_code}/invoice.pdf")
async def download_customer_invoice(
    order_code: str,
    phone: Optional[str] = Query(None),
    current_user: Optional[dict] = Depends(get_optional_user),
):
    """Download PDF invoice strictly for confirmed orders only."""
    code = order_code.strip().upper()
    order = await db_manager.db["orders"].find_one({"order_code": code})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    # Authorization: either admin, order owner, or matching customer phone
    is_authorized = False
    if current_user:
        if current_user.get("role") == "admin":
            is_authorized = True
        elif order.get("user_id") == current_user.get("sub") or (
            order.get("customer_email") and order.get("customer_email") == current_user.get("email")
        ):
            is_authorized = True
    if not is_authorized and phone:
        clean_in = "".join(ch for ch in phone if ch.isdigit())[-10:]
        clean_st = "".join(ch for ch in order.get("customer_phone", "") if ch.isdigit())[-10:]
        if clean_in and clean_in == clean_st:
            is_authorized = True

    if not is_authorized:
        raise HTTPException(status_code=403, detail="Not authorized to download this invoice.")

    if order.get("status") not in CONFIRMED_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Invoice PDF is only available after the order has been confirmed by the shopkeeper.",
        )

    shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
    pdf_bytes = generate_order_invoice_pdf(order, shop)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="KRANTI-BEEJ-INV-{code}.pdf"'},
    )


@router.get("/orders/track")
async def track_order(
    order_code: str = Query(..., min_length=4),
    phone: str = Query(..., min_length=6),
):
    code = order_code.strip().upper()
    clean_phone = "".join(ch for ch in phone if ch.isdigit())[-10:]
    order = await db_manager.db["orders"].find_one({"order_code": code})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found. Please check your Order ID.")
    stored_phone = "".join(ch for ch in order.get("customer_phone", "") if ch.isdigit())[-10:]
    if stored_phone != clean_phone:
        raise HTTPException(status_code=403, detail="Phone number does not match this Order ID.")
    return order


@router.get("/orders/my")
async def my_orders(current_user: dict = Depends(get_current_user)):
    orders = (
        await db_manager.db["orders"]
        .find({"$or": [{"user_id": current_user["sub"]}, {"customer_email": current_user["email"]}]})
        .sort("created_at", -1)
        .to_list(100)
    )
    return orders


@router.get("/wishlist")
async def get_wishlist(current_user: dict = Depends(get_current_user)):
    user = await db_manager.db["users"].find_one({"_id": current_user["sub"]})
    ids = (user or {}).get("wishlist", [])
    if not ids:
        return []
    prods = await db_manager.db["products"].find({"_id": {"$in": ids}, "is_active": True}).to_list(100)
    return [{**{k: v for k, v in p.items() if k != "_id"}, "id": p["_id"]} for p in prods]


@router.post("/wishlist/{product_id}")
async def toggle_wishlist(product_id: str, current_user: dict = Depends(get_current_user)):
    users = db_manager.db["users"]
    user = await users.find_one({"_id": current_user["sub"]})
    wishlist = (user or {}).get("wishlist", [])
    if product_id in wishlist:
        await users.update_one({"_id": current_user["sub"]}, {"$pull": {"wishlist": product_id}})
        added = False
    else:
        await users.update_one({"_id": current_user["sub"]}, {"$addToSet": {"wishlist": product_id}})
        added = True
    updated = await users.find_one({"_id": current_user["sub"]})
    return {"added": added, "wishlist": (updated or {}).get("wishlist", [])}
