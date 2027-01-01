"""Authentication & account routes (customer & admin) with login rate limiting and password reset."""
import time
import uuid
from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.config import settings
from app.database import db_manager, utc_now_iso
from app.models import (
    AdminResetPasswordRequest,
    ChangePasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)
from app.security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Sliding-window login rate limiter (max 6 failed attempts per 15 minutes per IP+email)
_FAILED_LOGINS = defaultdict(list)
RATE_LIMIT_MAX = 6
RATE_LIMIT_WINDOW_SEC = 900


def _rate_key(request: Request, email: str) -> str:
    ip = request.client.host if request.client else "unknown"
    return f"{ip}:{email.lower().strip()}"


def _check_rate_limit(key: str):
    now = time.time()
    attempts = [t for t in _FAILED_LOGINS[key] if now - t < RATE_LIMIT_WINDOW_SEC]
    _FAILED_LOGINS[key] = attempts
    if len(attempts) >= RATE_LIMIT_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait 15 minutes and try again.",
        )


def _record_failure(key: str):
    _FAILED_LOGINS[key].append(time.time())


def _clear_failures(key: str):
    _FAILED_LOGINS.pop(key, None)


def _safe_user(doc: dict) -> dict:
    return {
        "id": doc["_id"],
        "name": doc.get("name", ""),
        "email": doc.get("email", ""),
        "phone": doc.get("phone", ""),
        "role": doc.get("role", "customer"),
        "address": doc.get("address", ""),
        "wishlist": doc.get("wishlist", []),
        "created_at": doc.get("created_at", ""),
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest):
    users = db_manager.db["users"]
    email = payload.email.lower().strip()
    if await users.find_one({"email": email}):
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    user_doc = {
        "_id": uuid.uuid4().hex,
        "name": payload.name.strip(),
        "email": email,
        "phone": payload.phone.strip(),
        "password_hash": hash_password(payload.password),
        "role": "customer",
        "address": payload.address.strip(),
        "wishlist": [],
        "created_at": utc_now_iso(),
    }
    await users.insert_one(user_doc)
    token = create_access_token({"sub": user_doc["_id"], "email": email, "role": "customer"})
    return {"access_token": token, "token_type": "bearer", "user": _safe_user(user_doc)}


@router.post("/login")
async def login(payload: LoginRequest, request: Request):
    key = _rate_key(request, payload.email)
    _check_rate_limit(key)

    users = db_manager.db["users"]
    email = payload.email.lower().strip()
    user = await users.find_one({"email": email})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        _record_failure(key)
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    _clear_failures(key)
    token = create_access_token(
        {"sub": user["_id"], "email": user["email"], "role": user.get("role", "customer")}
    )
    return {"access_token": token, "token_type": "bearer", "user": _safe_user(user)}


@router.post("/admin-login")
async def admin_login(payload: LoginRequest, request: Request):
    key = _rate_key(request, f"admin:{payload.email}")
    _check_rate_limit(key)

    users = db_manager.db["users"]
    email = payload.email.lower().strip()
    user = await users.find_one({"email": email})
    if (
        not user
        or user.get("role") != "admin"
        or not verify_password(payload.password, user.get("password_hash", ""))
    ):
        _record_failure(key)
        raise HTTPException(status_code=401, detail="Invalid admin credentials.")

    _clear_failures(key)
    token = create_access_token(
        {"sub": user["_id"], "email": user["email"], "role": "admin"}
    )
    return {"access_token": token, "token_type": "bearer", "user": _safe_user(user)}


@router.post("/admin-reset-password")
async def admin_reset_password(payload: AdminResetPasswordRequest, request: Request):
    """Secure admin password reset protected by server-side ADMIN_RECOVERY_KEY in .env."""
    key = _rate_key(request, f"reset:{payload.email}")
    _check_rate_limit(key)

    if not settings.ADMIN_RECOVERY_KEY:
        raise HTTPException(
            status_code=503,
            detail="Admin password recovery is not configured. Set ADMIN_RECOVERY_KEY in .env on the server.",
        )

    if payload.recovery_key.strip() != settings.ADMIN_RECOVERY_KEY.strip():
        _record_failure(key)
        raise HTTPException(status_code=403, detail="Invalid recovery key.")

    users = db_manager.db["users"]
    email = payload.email.lower().strip()
    user = await users.find_one({"email": email, "role": "admin"})
    if not user:
        _record_failure(key)
        raise HTTPException(status_code=404, detail="Admin account not found.")

    await users.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": utc_now_iso()}},
    )
    _clear_failures(key)
    return {"message": "Admin password updated successfully. You may now sign in with your new password."}


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    current_user: dict = Depends(get_current_user),
):
    users = db_manager.db["users"]
    user = await users.find_one({"_id": current_user["sub"]})
    if not user or not verify_password(payload.current_password, user.get("password_hash", "")):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    await users.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": utc_now_iso()}},
    )
    return {"message": "Password changed successfully."}


@router.get("/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    user = await db_manager.db["users"].find_one({"_id": current_user["sub"]})
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return _safe_user(user)


@router.put("/me")
async def update_me(payload: ProfileUpdateRequest, current_user: dict = Depends(get_current_user)):
    updates = {k: v.strip() for k, v in payload.model_dump(exclude_none=True).items()}
    if updates:
        await db_manager.db["users"].update_one({"_id": current_user["sub"]}, {"$set": updates})
    user = await db_manager.db["users"].find_one({"_id": current_user["sub"]})
    return _safe_user(user)
