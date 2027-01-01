"""Public catalogue routes: products, categories, offers, banners, shop info."""
from typing import Optional
from fastapi import APIRouter, HTTPException, Query

from app.database import db_manager

router = APIRouter(prefix="/api", tags=["catalog"])


def _format_product(p: dict) -> dict:
    price = float(p.get("price", 0))
    disc_price = p.get("discount_price")
    discount = float(p.get("discount_percent", 0))
    if disc_price is not None and float(disc_price) > 0 and price > 0 and float(disc_price) < price:
        final_price = round(float(disc_price), 2)
        discount = round(((price - final_price) / price) * 100.0, 1)
    elif price > 0 and discount > 0:
        final_price = round(price * (1 - discount / 100.0), 2)
    else:
        final_price = price
    return {
        "id": p["_id"],
        "slug": p.get("slug", p["_id"]),
        "name_en": p.get("name_en", ""),
        "name_hi": p.get("name_hi", "") or p.get("name_en", ""),
        "category_slug": p.get("category_slug", ""),
        "product_type": p.get("product_type", "Seed"),
        "brand": p.get("brand", ""),
        "price": price,
        "discount_price": float(disc_price) if disc_price is not None else None,
        "discount_percent": discount,
        "final_price": final_price,
        "unit": p.get("unit", ""),
        "stock": int(p.get("stock", 0)),
        "availability": p.get("availability", "enquiry_only"),
        "image": p.get("image", "/static/images/cat-seeds.jpg"),
        "gallery": p.get("gallery") or [p.get("image", "/static/images/cat-seeds.jpg")],
        "description_en": p.get("description_en", ""),
        "description_hi": p.get("description_hi", "") or p.get("description_en", ""),
        "specifications": p.get("specifications") or {},
        "suitable_crops": p.get("suitable_crops") or [],
        "crop_stages": p.get("crop_stages") or [],
        "approved_label_problems": p.get("approved_label_problems") or [],
        "label_instructions": p.get("label_instructions", ""),
        "safety_precautions": p.get("safety_precautions", ""),
        "min_stock_level": int(p.get("min_stock_level", 5)),
        "is_demo": bool(p.get("is_demo", False)),
        "is_trending": bool(p.get("is_trending", False)),
        "is_bestseller": bool(p.get("is_bestseller", False)),
        "is_active": bool(p.get("is_active", True)),
        "created_at": p.get("created_at", ""),
    }


@router.get("/shop-info")
async def get_shop_info():
    info = await db_manager.db["shop_info"].find_one({"_id": "primary"})
    return info or {}


@router.get("/categories")
async def list_categories():
    cats = await db_manager.db["categories"].find({"is_active": True}).sort("display_order", 1).to_list(100)
    prods = await db_manager.db["products"].find({"is_active": True, "is_demo": {"$ne": True}}).to_list(1000)
    counts = {}
    for p in prods:
        slug = p.get("category_slug", "")
        counts[slug] = counts.get(slug, 0) + 1
    result = []
    for c in cats:
        item = dict(c)
        item["id"] = item.pop("_id")
        item["product_count"] = counts.get(item["slug"], 0)
        result.append(item)
    return result


@router.get("/products")
async def list_products(
    search: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    availability: Optional[str] = Query(None),
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    trending: Optional[bool] = Query(None),
    bestseller: Optional[bool] = Query(None),
    sort: Optional[str] = Query("newest"),
):
    query: dict = {"is_active": True, "is_demo": {"$ne": True}}
    if category:
        query["category_slug"] = category
    if brand:
        query["brand"] = brand
    if availability:
        query["availability"] = availability
    if trending is True:
        query["is_trending"] = True
    if bestseller is True:
        query["is_bestseller"] = True
    if search:
        q = search.strip()
        query["$or"] = [
            {"name_en": {"$regex": q, "$options": "i"}},
            {"name_hi": {"$regex": q, "$options": "i"}},
            {"brand": {"$regex": q, "$options": "i"}},
            {"description_en": {"$regex": q, "$options": "i"}},
            {"category_slug": {"$regex": q, "$options": "i"}},
        ]

    docs = await db_manager.db["products"].find(query).to_list(500)
    items = [_format_product(d) for d in docs]

    if min_price is not None:
        items = [i for i in items if i["final_price"] >= min_price]
    if max_price is not None:
        items = [i for i in items if i["final_price"] <= max_price]

    if sort == "price_asc":
        items.sort(key=lambda x: x["final_price"])
    elif sort == "price_desc":
        items.sort(key=lambda x: x["final_price"], reverse=True)
    elif sort == "name":
        items.sort(key=lambda x: x["name_en"].lower())
    else:
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)

    # Distinct brands for filter dropdown
    all_active = await db_manager.db["products"].find({"is_active": True, "is_demo": {"$ne": True}}).to_list(500)
    brands = sorted({p.get("brand", "") for p in all_active if p.get("brand")})

    return {"items": items, "total": len(items), "brands": brands}


@router.get("/products/{slug_or_id}")
async def get_product(slug_or_id: str):
    prod = await db_manager.db["products"].find_one(
        {"$or": [{"slug": slug_or_id}, {"_id": slug_or_id}], "is_active": True, "is_demo": {"$ne": True}}
    )
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    formatted = _format_product(prod)

    # Related products
    rel_docs = (
        await db_manager.db["products"]
        .find({"category_slug": formatted["category_slug"], "is_active": True, "is_demo": {"$ne": True}})
        .to_list(6)
    )
    related = [_format_product(r) for r in rel_docs if r["_id"] != prod["_id"]][:4]
    return {"product": formatted, "related": related}


@router.get("/offers")
async def list_offers():
    docs = await db_manager.db["offers"].find({"is_active": True, "is_demo": {"$ne": True}}).to_list(20)
    return [{**{k: v for k, v in d.items() if k != "_id"}, "id": d["_id"]} for d in docs]


@router.get("/banners")
async def list_banners():
    docs = await db_manager.db["banners"].find({"is_active": True}).to_list(20)
    return [{**{k: v for k, v in d.items() if k != "_id"}, "id": d["_id"]} for d in docs]
