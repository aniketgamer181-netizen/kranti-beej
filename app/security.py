"""Security utilities: bcrypt hashing, JWT auth, RBAC, and safe image uploads."""
import io
import os
import secrets
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import bcrypt
from fastapi import Depends, HTTPException, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from PIL import Image, UnidentifiedImageError

from app.config import BASE_DIR, settings

bearer_scheme = HTTPBearer(auto_error=False)

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _get_jwt_secret() -> str:
    secret = settings.JWT_SECRET
    if not secret or secret == "CHANGE_ME_TO_A_STRONG_RANDOM_SECRET":
        # Ephemeral runtime secret if env was not configured
        if not hasattr(_get_jwt_secret, "_fallback"):
            _get_jwt_secret._fallback = secrets.token_urlsafe(48)
        return _get_jwt_secret._fallback
    return secret


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(data: Dict[str, Any], expires_minutes: Optional[int] = None) -> str:
    payload = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.JWT_EXPIRE_MINUTES
    )
    payload.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    return jwt.encode(payload, _get_jwt_secret(), algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(token, _get_jwt_secret(), algorithms=[settings.JWT_ALGORITHM])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc


async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Optional[Dict[str, Any]]:
    if not credentials:
        return None
    return decode_access_token(credentials.credentials)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Dict[str, Any]:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return decode_access_token(credentials.credentials)


async def require_admin(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required.",
        )
    return user


async def save_validated_image(file: UploadFile, subdir: str = "products") -> str:
    """Safely validate and save an uploaded image using Pillow."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing image filename.")

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Allowed formats: JPG, JPEG, PNG, WEBP.",
        )

    raw = await file.read()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"Image exceeds maximum allowed size of {settings.MAX_UPLOAD_MB} MB.",
        )

    try:
        img = Image.open(io.BytesIO(raw))
        img.verify()
        img = Image.open(io.BytesIO(raw))
        fmt = (img.format or "").upper()
        if fmt not in ALLOWED_IMAGE_FORMATS:
            raise HTTPException(status_code=400, detail="Invalid image format.")
        # Normalize and strip metadata by re-saving
        if img.mode in ("RGBA", "P") and fmt == "JPEG":
            img = img.convert("RGB")
        img.thumbnail((1600, 1600))
    except HTTPException:
        raise
    except (UnidentifiedImageError, Exception) as exc:
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid image.") from exc

    target_dir = UPLOAD_DIR / subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_ext = ".jpg" if fmt == "JPEG" else (".png" if fmt == "PNG" else ".webp")
    filename = f"{uuid.uuid4().hex}{safe_ext}"
    dest = target_dir / filename
    img.save(dest, format=fmt, optimize=True)
    return f"/static/uploads/{subdir}/{filename}"
