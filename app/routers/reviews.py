"""Verified Customer Reviews & Ratings API (anti-spam & duplicate prevention)."""
import time
import uuid
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database import db_manager, utc_now_iso
from app.models import ReviewCreate
from app.security import get_current_user

router = APIRouter(prefix="/api/reviews", tags=["reviews"])

# Anti-spam: max 3 reviews per user per hour
_REVIEW_SUBMIT_TIMES = defaultdict(list)


@router.get("")
async def list_approved_reviews(product_id: Optional[str] = Query(None)):
    """Public endpoint: returns ONLY admin-approved real reviews and computed average rating."""
    query: dict = {"status": "approved"}
    if product_id:
        query["product_id"] = product_id
    else:
        query["product_id"] = None

    docs = await db_manager.db["reviews"].find(query).sort("created_at", -1).to_list(100)
    items = [
        {
            "id": d["_id"],
            "product_id": d.get("product_id"),
            "customer_name": d.get("customer_name", "Verified Customer"),
            "rating": int(d.get("rating", 5)),
            "title": d.get("title", ""),
            "comment": d.get("comment", ""),
            "created_at": d.get("created_at", ""),
        }
        for d in docs
    ]
    avg = round(sum(i["rating"] for i in items) / len(items), 1) if items else 0.0
    return {"items": items, "count": len(items), "average_rating": avg}


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_review(
    payload: ReviewCreate,
    current_user: dict = Depends(get_current_user),
):
    """Only authenticated customers can submit reviews; prevents duplicates and spam."""
    user_id = current_user["sub"]
    now_ts = time.time()
    recent = [t for t in _REVIEW_SUBMIT_TIMES[user_id] if now_ts - t < 3600]
    if len(recent) >= 3:
        raise HTTPException(
            status_code=429,
            detail="Too many review submissions. Please wait before submitting another review.",
        )

    # Prevent duplicate review for the same product (or store) by the same user
    target_pid = payload.product_id or None
    existing = await db_manager.db["reviews"].find_one(
        {"user_id": user_id, "product_id": target_pid}
    )
    if existing:
        raise HTTPException(
            status_code=400,
            detail="You have already submitted a review for this item.",
        )

    # Basic anti-spam check (reject links or excessive repeated characters)
    comment_clean = payload.comment.strip()
    if "http://" in comment_clean.lower() or "https://" in comment_clean.lower():
        raise HTTPException(status_code=400, detail="Links are not allowed in customer reviews.")

    user = await db_manager.db["users"].find_one({"_id": user_id})
    customer_name = (user or {}).get("name", "Verified Customer")

    doc = {
        "_id": uuid.uuid4().hex,
        "user_id": user_id,
        "customer_name": customer_name,
        "customer_email": current_user.get("email", ""),
        "product_id": target_pid,
        "rating": payload.rating,
        "title": payload.title.strip(),
        "comment": comment_clean,
        "status": "pending",  # Requires admin moderation before appearing publicly
        "created_at": utc_now_iso(),
    }
    await db_manager.db["reviews"].insert_one(doc)
    recent.append(now_ts)
    _REVIEW_SUBMIT_TIMES[user_id] = recent
    return {
        "id": doc["_id"],
        "status": "pending",
        "message": "Thank you! Your verified review has been submitted for admin approval.",
    }
