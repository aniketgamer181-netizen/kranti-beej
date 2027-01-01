"""AI Agriculture Assistant API routes (text + crop image analysis)."""
import io
from typing import Optional
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from app.config import settings
from app.models import AIChatRequest, ProductRecommendationRequest
from app.services.ai_assistant import AIProviderError, analyze_crop_photo, generate_agri_response
from app.services.recommender import recommend_products

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/status")
async def ai_status():
    """Report backend AI API configuration status without exposing any keys."""
    return {
        "gemini_configured": bool(settings.GEMINI_API_KEY),
        "gemini_model": settings.GEMINI_MODEL,
        "openai_configured": bool(settings.OPENAI_API_KEY),
        "openai_model": settings.OPENAI_MODEL,
        "real_ai_required": True,
    }


@router.post("/chat")
async def ai_chat(payload: AIChatRequest):
    try:
        return await generate_agri_response(
            message=payload.message,
            language=payload.language,
            crop=payload.crop,
            topic=payload.topic,
            history=[t.model_dump() for t in payload.history[-10:]],
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/recommend")
async def ai_recommend_products(payload: ProductRecommendationRequest):
    """AI Smart Product Recommendation strictly from live available KRANTI BEEJ inventory."""
    return await recommend_products(payload.model_dump())


@router.post("/analyze-image")
async def ai_analyze_image(
    message: str = Form(default="Please share preliminary observations for this crop photo."),
    language: str = Form(default="en"),
    crop: Optional[str] = Form(default=None),
    image: UploadFile = File(...),
):
    raw = await image.read()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"Image exceeds maximum size of {settings.MAX_UPLOAD_MB} MB.",
        )

    try:
        img = Image.open(io.BytesIO(raw))
        img.verify()
        img = Image.open(io.BytesIO(raw))
        fmt = (img.format or "").upper()
        if fmt not in {"JPEG", "PNG", "WEBP"}:
            raise HTTPException(status_code=400, detail="Unsupported image format. Use JPG, PNG, or WEBP.")
        # Resize for safe, fast multimodal analysis
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.thumbnail((1024, 1024))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        clean_bytes = buf.getvalue()
    except HTTPException:
        raise
    except (UnidentifiedImageError, Exception) as exc:
        raise HTTPException(status_code=400, detail="Invalid image file.") from exc

    return await analyze_crop_photo(
        message=message,
        language=language,
        crop=crop,
        image_bytes=clean_bytes,
        mime_type="image/jpeg",
    )
