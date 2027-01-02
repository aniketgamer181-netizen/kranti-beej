"""Protected Admin Dashboard API routes (RBAC: admin only)."""
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile, status

from app.config import settings
from app.database import db_manager, slugify, utc_now_iso
from app.models import (
    BannerCreate,
    BannerUpdate,
    CategoryCreate,
    CategoryUpdate,
    OfferCreate,
    OfferUpdate,
    OrderStatusUpdate,
    ProductCreate,
    ProductUpdate,
    ReviewModeration,
    ShopInfoUpdate,
    StockQuickUpdate,
)
from app.security import require_admin, save_validated_image
from app.services.backup import BACKUP_DIR, create_backup, list_backups, restore_backup
from app.services.email_service import is_email_configured
from app.services.invoice import CONFIRMED_STATUSES, generate_order_invoice_pdf
from app.services.qr_code import build_product_qr_url, generate_qr_label_pdf, generate_qr_svg
from app.services.whatsapp import notify_customer_order_confirmed

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])

VALID_ORDER_STATUSES = {
    "pending_acceptance",
    "accepted",
    "packed",
    "dispatched",
    "delivered",
    "rejected",
}


# --- Dashboard Overview & Sales Reports ---
@router.get("/overview")
async def admin_overview():
    products = await db_manager.db["products"].find({}).to_list(1000)
    categories = await db_manager.db["categories"].find({}).to_list(100)
    orders = await db_manager.db["orders"].find({}).sort("created_at", -1).to_list(1000)
    users = await db_manager.db["users"].find({"role": "customer"}).to_list(1000)
    enquiries = await db_manager.db["enquiries"].find({}).sort("created_at", -1).to_list(200)

    pending_orders = [o for o in orders if o.get("status") == "pending_acceptance"]
    accepted_orders = [
        o for o in orders if o.get("status") in {"accepted", "packed", "dispatched", "delivered"}
    ]
    delivered_orders = [o for o in orders if o.get("status") == "delivered"]
    accepted_revenue = round(sum(float(o.get("subtotal", 0)) for o in accepted_orders), 2)
    delivered_revenue = round(sum(float(o.get("subtotal", 0)) for o in delivered_orders), 2)

    status_breakdown = {}
    for o in orders:
        st = o.get("status", "pending_acceptance")
        status_breakdown[st] = status_breakdown.get(st, 0) + 1

    # Automatic Low-Stock & Out-of-Stock Alerts
    low_stock_alerts = []
    for p in products:
        stock = int(p.get("stock", 0))
        min_lvl = int(p.get("min_stock_level", 5))
        if stock <= 0 or stock <= min_lvl:
            low_stock_alerts.append(
                {
                    "id": p["_id"],
                    "name_en": p.get("name_en", ""),
                    "brand": p.get("brand", ""),
                    "stock": stock,
                    "min_stock_level": min_lvl,
                    "alert_type": "out_of_stock" if stock <= 0 else "low_stock",
                }
            )

    pending_reviews = await db_manager.db["reviews"].count_documents({"status": "pending"})

    return {
        "metrics": {
            "total_products": len(products),
            "total_categories": len(categories),
            "total_customers": len(users),
            "total_orders": len(orders),
            "pending_orders": len(pending_orders),
            "accepted_orders": len(accepted_orders),
            "delivered_orders": len(delivered_orders),
            "accepted_revenue": accepted_revenue,
            "delivered_revenue": delivered_revenue,
            "open_enquiries": sum(1 for e in enquiries if e.get("status") != "resolved"),
            "low_stock_count": len(low_stock_alerts),
            "out_of_stock_count": sum(1 for a in low_stock_alerts if a["alert_type"] == "out_of_stock"),
            "pending_reviews": pending_reviews,
        },
        "low_stock_alerts": low_stock_alerts,
        "status_breakdown": status_breakdown,
        "recent_orders": orders[:8],
        "recent_enquiries": enquiries[:6],
        "db_mode": db_manager.mode,
        "email_configured": is_email_configured(),
    }


# --- Image Upload ---
@router.post("/upload-image")
async def admin_upload_image(file: UploadFile = File(...), folder: str = "products"):
    safe_folder = "banners" if folder == "banners" else "products"
    url = await save_validated_image(file, subdir=safe_folder)
    return {"url": url}


# --- Products CRUD, Search/Filter & Quick Stock Update ---
def _sync_discount_and_availability(doc: dict):
    price = float(doc.get("price", 0))
    dprice = doc.get("discount_price")
    if dprice is not None:
        dprice = float(dprice)
        if price > 0 and dprice >= price:
            raise HTTPException(status_code=400, detail="Discount price must be less than regular price.")
        doc["discount_percent"] = round(((price - dprice) / price) * 100.0, 1) if (price > 0 and dprice > 0) else 0.0
    stock = int(doc.get("stock", 0))
    min_lvl = int(doc.get("min_stock_level", 5))
    if stock == 0 and doc.get("availability") != "enquiry_only":
        doc["availability"] = "out_of_stock"
    elif 0 < stock <= min_lvl and doc.get("availability") == "in_stock":
        doc["availability"] = "limited"


@router.get("/products")
async def admin_list_products(
    search: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    product_type: Optional[str] = Query(None),
    active_status: Optional[str] = Query(None),  # active | inactive
    stock_status: Optional[str] = Query(None),   # low | out | healthy
):
    query: dict = {}
    if category:
        query["category_slug"] = category
    if product_type:
        query["product_type"] = product_type
    if active_status == "active":
        query["is_active"] = True
    elif active_status == "inactive":
        query["is_active"] = False
    if search:
        q = search.strip()
        query["$or"] = [
            {"name_en": {"$regex": q, "$options": "i"}},
            {"name_hi": {"$regex": q, "$options": "i"}},
            {"brand": {"$regex": q, "$options": "i"}},
            {"category_slug": {"$regex": q, "$options": "i"}},
        ]

    docs = await db_manager.db["products"].find(query).sort("created_at", -1).to_list(1000)
    items = []
    for d in docs:
        stock = int(d.get("stock", 0))
        min_lvl = int(d.get("min_stock_level", 5))
        if stock_status == "out" and stock > 0:
            continue
        if stock_status == "low" and not (0 < stock <= min_lvl):
            continue
        if stock_status == "healthy" and stock <= min_lvl:
            continue
        item = {k: v for k, v in d.items() if k != "_id"}
        item["id"] = d["_id"]
        item["stock_alert"] = "out_of_stock" if stock <= 0 else ("low_stock" if stock <= min_lvl else "ok")
        items.append(item)
    return items


@router.post("/products", status_code=status.HTTP_201_CREATED)
async def admin_create_product(payload: ProductCreate):
    prod_id = uuid.uuid4().hex
    slug = slugify(payload.slug or payload.name_en)
    if await db_manager.db["products"].find_one({"slug": slug}):
        slug = f"{slug}-{prod_id[:5]}"
    doc = payload.model_dump()
    _sync_discount_and_availability(doc)
    doc["_id"] = prod_id
    doc["slug"] = slug
    if not doc["gallery"]:
        doc["gallery"] = [doc["image"]]
    doc["created_at"] = utc_now_iso()
    doc["updated_at"] = doc["created_at"]
    await db_manager.db["products"].insert_one(doc)
    return {**{k: v for k, v in doc.items() if k != "_id"}, "id": prod_id}


@router.put("/products/{product_id}")
async def admin_update_product(product_id: str, payload: ProductUpdate):
    existing = await db_manager.db["products"].find_one({"_id": product_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found.")
    updates = payload.model_dump(exclude_none=True)
    merged = {**existing, **updates}
    _sync_discount_and_availability(merged)
    updates["discount_percent"] = merged.get("discount_percent", 0.0)
    updates["availability"] = merged.get("availability", existing.get("availability", "in_stock"))
    updates["updated_at"] = utc_now_iso()
    await db_manager.db["products"].update_one({"_id": product_id}, {"$set": updates})
    updated = await db_manager.db["products"].find_one({"_id": product_id})
    return {**{k: v for k, v in updated.items() if k != "_id"}, "id": updated["_id"]}


@router.patch("/products/{product_id}/stock")
async def admin_quick_update_stock(product_id: str, payload: StockQuickUpdate):
    existing = await db_manager.db["products"].find_one({"_id": product_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found.")
    min_lvl = payload.min_stock_level if payload.min_stock_level is not None else int(existing.get("min_stock_level", 5))
    new_avail = "out_of_stock" if payload.stock == 0 else ("limited" if payload.stock <= min_lvl else "in_stock")
    updates = {
        "stock": payload.stock,
        "min_stock_level": min_lvl,
        "availability": new_avail,
        "updated_at": utc_now_iso(),
    }
    await db_manager.db["products"].update_one({"_id": product_id}, {"$set": updates})
    updated = await db_manager.db["products"].find_one({"_id": product_id})
    return {**{k: v for k, v in updated.items() if k != "_id"}, "id": updated["_id"]}


@router.delete("/products/{product_id}")
async def admin_delete_product(product_id: str):
    res = await db_manager.db["products"].delete_one({"_id": product_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Product not found.")
    return {"deleted": True, "id": product_id}


# --- Unique Product QR Code Generation (SVG + Printable PDF Label) ---
@router.get("/products/{product_id}/qr")
async def admin_get_product_qr(product_id: str, request: Request):
    prod = await db_manager.db["products"].find_one({"_id": product_id})
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    qr_url = build_product_qr_url(prod["_id"], str(request.base_url))
    svg = generate_qr_svg(qr_url, size=260)
    return {
        "product_id": prod["_id"],
        "slug": prod.get("slug", prod["_id"]),
        "name_en": prod.get("name_en", ""),
        "name_hi": prod.get("name_hi", ""),
        "brand": prod.get("brand", ""),
        "unit": prod.get("unit", ""),
        "qr_url": qr_url,
        "svg": svg,
    }


@router.get("/products/{product_id}/qr.svg")
async def admin_download_product_qr_svg(product_id: str, request: Request):
    prod = await db_manager.db["products"].find_one({"_id": product_id})
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    qr_url = build_product_qr_url(prod["_id"], str(request.base_url))
    svg = generate_qr_svg(qr_url, size=360)
    fname = f"KRANTI-BEEJ-QR-{prod.get('slug', product_id)}.svg"
    return Response(
        content=svg.encode("utf-8"),
        media_type="image/svg+xml",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/products/{product_id}/qr.pdf")
async def admin_download_product_qr_pdf(product_id: str, request: Request):
    prod = await db_manager.db["products"].find_one({"_id": product_id})
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
    qr_url = build_product_qr_url(prod["_id"], str(request.base_url))
    pdf_bytes = generate_qr_label_pdf(prod, qr_url, shop)
    fname = f"KRANTI-BEEJ-QR-{prod.get('slug', product_id)}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# --- Categories CRUD ---
@router.get("/categories")
async def admin_list_categories():
    docs = await db_manager.db["categories"].find({}).sort("display_order", 1).to_list(100)
    return [{**{k: v for k, v in d.items() if k != "_id"}, "id": d["_id"]} for d in docs]


@router.post("/categories", status_code=status.HTTP_201_CREATED)
async def admin_create_category(payload: CategoryCreate):
    slug = slugify(payload.slug or payload.name_en)
    if await db_manager.db["categories"].find_one({"slug": slug}):
        raise HTTPException(status_code=400, detail="Category slug already exists.")
    cid = f"cat-{slug}"
    doc = payload.model_dump()
    doc["_id"] = cid
    doc["slug"] = slug
    await db_manager.db["categories"].insert_one(doc)
    return {**{k: v for k, v in doc.items() if k != "_id"}, "id": cid}


@router.put("/categories/{category_id}")
async def admin_update_category(category_id: str, payload: CategoryUpdate):
    updates = payload.model_dump(exclude_none=True)
    res = await db_manager.db["categories"].update_one({"_id": category_id}, {"$set": updates})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Category not found.")
    updated = await db_manager.db["categories"].find_one({"_id": category_id})
    return {**{k: v for k, v in updated.items() if k != "_id"}, "id": updated["_id"]}


@router.delete("/categories/{category_id}")
async def admin_delete_category(category_id: str):
    res = await db_manager.db["categories"].delete_one({"_id": category_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Category not found.")
    return {"deleted": True, "id": category_id}


# --- Orders Management ---
@router.get("/orders")
async def admin_list_orders():
    return await db_manager.db["orders"].find({}).sort("created_at", -1).to_list(500)


@router.put("/orders/{order_code}/status")
async def admin_update_order_status(order_code: str, payload: OrderStatusUpdate):
    st = payload.status.strip().lower()
    if st not in VALID_ORDER_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status. Allowed: {sorted(VALID_ORDER_STATUSES)}")
    order = await db_manager.db["orders"].find_one({"order_code": order_code})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    now = utc_now_iso()
    stock_deducted = bool(order.get("stock_deducted", False))
    prod_col = db_manager.db["products"]

    # Safe stock update when order is accepted/confirmed
    if st in CONFIRMED_STATUSES and not stock_deducted:
        for item in order.get("items", []):
            prod = await prod_col.find_one({"_id": item["product_id"]})
            if not prod:
                continue
            curr_stock = int(prod.get("stock", 0))
            qty = int(item.get("quantity", 1))
            new_stock = max(0, curr_stock - qty)
            min_lvl = int(prod.get("min_stock_level", 5))
            new_avail = "out_of_stock" if new_stock == 0 else ("limited" if new_stock <= min_lvl else "in_stock")
            await prod_col.update_one(
                {"_id": prod["_id"]},
                {"$set": {"stock": new_stock, "availability": new_avail, "updated_at": now}},
            )
        stock_deducted = True
    elif st == "rejected" and stock_deducted:
        # Restore stock safely if a previously accepted order is rejected
        for item in order.get("items", []):
            prod = await prod_col.find_one({"_id": item["product_id"]})
            if not prod:
                continue
            curr_stock = int(prod.get("stock", 0))
            qty = int(item.get("quantity", 1))
            new_stock = curr_stock + qty
            min_lvl = int(prod.get("min_stock_level", 5))
            new_avail = "limited" if new_stock <= min_lvl else "in_stock"
            await prod_col.update_one(
                {"_id": prod["_id"]},
                {"$set": {"stock": new_stock, "availability": new_avail, "updated_at": now}},
            )
        stock_deducted = False

    history = list(order.get("status_history", []))
    history.append(
        {
            "status": st,
            "note": (payload.admin_note or f"Status updated to {st} by shopkeeper.").strip(),
            "timestamp": now,
        }
    )
    await db_manager.db["orders"].update_one(
        {"order_code": order_code},
        {
            "$set": {
                "status": st,
                "stock_deducted": stock_deducted,
                "status_history": history,
                "updated_at": now,
            }
        },
    )
    updated_order = await db_manager.db["orders"].find_one({"order_code": order_code})
    whatsapp_confirm = None
    if st == "accepted":
        whatsapp_confirm = await notify_customer_order_confirmed(updated_order)
    return {**updated_order, "whatsapp_confirmation": whatsapp_confirm}


@router.get("/orders/{order_code}/invoice.pdf")
async def admin_download_invoice(order_code: str):
    code = order_code.strip().upper()
    order = await db_manager.db["orders"].find_one({"order_code": code})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.get("status") not in CONFIRMED_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Cannot generate final invoice for an unconfirmed order.",
        )
    shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
    pdf_bytes = generate_order_invoice_pdf(order, shop)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="KRANTI-BEEJ-INV-{code}.pdf"'},
    )


# --- Reviews Moderation ---
@router.get("/reviews")
async def admin_list_reviews():
    docs = await db_manager.db["reviews"].find({}).sort("created_at", -1).to_list(300)
    return [{**{k: v for k, v in d.items() if k != "_id"}, "id": d["_id"]} for d in docs]


@router.put("/reviews/{review_id}")
async def admin_moderate_review(review_id: str, payload: ReviewModeration):
    st = payload.status.strip().lower()
    if st not in {"approved", "rejected", "hidden", "pending"}:
        raise HTTPException(status_code=400, detail="Invalid review status.")
    res = await db_manager.db["reviews"].update_one(
        {"_id": review_id}, {"$set": {"status": st, "moderated_at": utc_now_iso()}}
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Review not found.")
    return {"id": review_id, "status": st}


# --- Database Backup & Secure Restore ---
@router.get("/backups")
async def admin_list_backups():
    shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
    return {
        "schedule_interval_hours": int(shop.get("backup_interval_hours", settings.BACKUP_INTERVAL_HOURS)),
        "backups": await list_backups(),
    }


@router.post("/backups", status_code=status.HTTP_201_CREATED)
async def admin_create_backup(admin_user: dict = Depends(require_admin)):
    rec = await create_backup(trigger="manual", created_by=admin_user.get("email", "admin"))
    return rec


@router.get("/backups/{backup_id}/download")
async def admin_download_backup(backup_id: str):
    rec = await db_manager.db["backup_history"].find_one({"backup_id": backup_id})
    if not rec:
        raise HTTPException(status_code=404, detail="Backup not found.")
    path = BACKUP_DIR / rec["filename"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Backup file not found on disk.")
    return Response(
        content=path.read_bytes(),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{rec["filename"]}"'},
    )


@router.post("/backups/{backup_id}/restore")
async def admin_restore_backup(backup_id: str, admin_user: dict = Depends(require_admin)):
    try:
        return await restore_backup(backup_id, restored_by=admin_user.get("email", "admin"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Customers ---
@router.get("/customers")
async def admin_list_customers():
    docs = await db_manager.db["users"].find({"role": "customer"}).sort("created_at", -1).to_list(500)
    return [
        {
            "id": u["_id"],
            "name": u.get("name", ""),
            "email": u.get("email", ""),
            "phone": u.get("phone", ""),
            "address": u.get("address", ""),
            "created_at": u.get("created_at", ""),
        }
        for u in docs
    ]


# --- Offers CRUD ---
@router.get("/offers")
async def admin_list_offers():
    docs = await db_manager.db["offers"].find({}).to_list(100)
    return [{**{k: v for k, v in d.items() if k != "_id"}, "id": d["_id"]} for d in docs]


@router.post("/offers", status_code=status.HTTP_201_CREATED)
async def admin_create_offer(payload: OfferCreate):
    oid = f"offer-{uuid.uuid4().hex[:8]}"
    doc = payload.model_dump()
    doc["_id"] = oid
    doc["created_at"] = utc_now_iso()
    await db_manager.db["offers"].insert_one(doc)
    return {**{k: v for k, v in doc.items() if k != "_id"}, "id": oid}


@router.put("/offers/{offer_id}")
async def admin_update_offer(offer_id: str, payload: OfferUpdate):
    updates = payload.model_dump(exclude_none=True)
    res = await db_manager.db["offers"].update_one({"_id": offer_id}, {"$set": updates})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Offer not found.")
    updated = await db_manager.db["offers"].find_one({"_id": offer_id})
    return {**{k: v for k, v in updated.items() if k != "_id"}, "id": updated["_id"]}


@router.delete("/offers/{offer_id}")
async def admin_delete_offer(offer_id: str):
    res = await db_manager.db["offers"].delete_one({"_id": offer_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Offer not found.")
    return {"deleted": True}


# --- Banners CRUD ---
@router.get("/banners")
async def admin_list_banners():
    docs = await db_manager.db["banners"].find({}).to_list(50)
    return [{**{k: v for k, v in d.items() if k != "_id"}, "id": d["_id"]} for d in docs]


@router.post("/banners", status_code=status.HTTP_201_CREATED)
async def admin_create_banner(payload: BannerCreate):
    bid = f"banner-{uuid.uuid4().hex[:8]}"
    doc = payload.model_dump()
    doc["_id"] = bid
    doc["created_at"] = utc_now_iso()
    await db_manager.db["banners"].insert_one(doc)
    return {**{k: v for k, v in doc.items() if k != "_id"}, "id": bid}


@router.put("/banners/{banner_id}")
async def admin_update_banner(banner_id: str, payload: BannerUpdate):
    updates = payload.model_dump(exclude_none=True)
    res = await db_manager.db["banners"].update_one({"_id": banner_id}, {"$set": updates})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Banner not found.")
    updated = await db_manager.db["banners"].find_one({"_id": banner_id})
    return {**{k: v for k, v in updated.items() if k != "_id"}, "id": updated["_id"]}


@router.delete("/banners/{banner_id}")
async def admin_delete_banner(banner_id: str):
    res = await db_manager.db["banners"].delete_one({"_id": banner_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Banner not found.")
    return {"deleted": True}


# --- Enquiries ---
@router.get("/enquiries")
async def admin_list_enquiries():
    docs = await db_manager.db["enquiries"].find({}).sort("created_at", -1).to_list(200)
    return [{**{k: v for k, v in d.items() if k != "_id"}, "id": d["_id"]} for d in docs]


@router.put("/enquiries/{enquiry_id}/resolve")
async def admin_resolve_enquiry(enquiry_id: str):
    res = await db_manager.db["enquiries"].update_one(
        {"_id": enquiry_id}, {"$set": {"status": "resolved", "resolved_at": utc_now_iso()}}
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Enquiry not found.")
    return {"id": enquiry_id, "status": "resolved"}


# --- Shop Information ---
@router.put("/shop-info")
async def admin_update_shop_info(payload: ShopInfoUpdate):
    updates = payload.model_dump(exclude_none=True)
    updates["updated_at"] = utc_now_iso()
    await db_manager.db["shop_info"].update_one({"_id": "primary"}, {"$set": updates}, upsert=True)
    return await db_manager.db["shop_info"].find_one({"_id": "primary"})


# --- Safe SMTP Diagnostics (Admin-Only, Never Exposes Secrets) ---
@router.get("/smtp-status")
async def admin_smtp_status():
    from app.services.email_service import get_smtp_diagnostics

    return get_smtp_diagnostics()
