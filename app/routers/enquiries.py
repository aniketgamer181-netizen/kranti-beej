"""Customer enquiries and newsletter subscription routes."""
import uuid
from fastapi import APIRouter, status

from app.database import db_manager, utc_now_iso
from app.models import EnquiryCreate, NewsletterSubscribe

router = APIRouter(prefix="/api", tags=["enquiries"])


@router.post("/enquiries", status_code=status.HTTP_201_CREATED)
async def create_enquiry(payload: EnquiryCreate):
    doc = {
        "_id": uuid.uuid4().hex,
        "name": payload.name.strip(),
        "phone": payload.phone.strip(),
        "email": (payload.email or "").strip().lower(),
        "subject": payload.subject.strip(),
        "message": payload.message.strip(),
        "status": "new",
        "created_at": utc_now_iso(),
    }
    await db_manager.db["enquiries"].insert_one(doc)
    return {"id": doc["_id"], "message": "Enquiry submitted successfully. We will contact you soon."}


@router.post("/newsletter", status_code=status.HTTP_201_CREATED)
async def subscribe_newsletter(payload: NewsletterSubscribe):
    val = payload.email_or_phone.strip().lower()
    col = db_manager.db["newsletter"]
    existing = await col.find_one({"contact": val})
    if not existing:
        await col.insert_one({"_id": uuid.uuid4().hex, "contact": val, "created_at": utc_now_iso()})
    return {"message": "Subscribed to KRANTI BEEJ seasonal crop alerts and updates."}
