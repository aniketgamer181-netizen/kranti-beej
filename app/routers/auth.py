"""Authentication & account routes (customer & admin) with login rate limiting and password reset."""
import hashlib
import secrets
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.config import settings
from app.database import db_manager, utc_now_iso
from app.models import (
    AdminResetPasswordRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    ResetPasswordConfirmRequest,
    ResetPasswordWithOtpRequest,
    VerifyOtpRequest,
)
from app.security import create_access_token, get_current_user, hash_password, verify_password
from app.services.email_service import (
    SMTPDeliveryError,
    is_email_configured,
    send_password_reset_email,
    send_password_reset_otp_email,
)
from app.services.qr_code import build_website_qr_url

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


# Sliding-window forgot-password rate limiter (max 5 requests per 15 minutes per IP/email)
_FORGOT_REQUESTS = defaultdict(list)
FORGOT_LIMIT_MAX = 5
RESET_TOKEN_EXPIRE_MINUTES = 15


def _check_forgot_rate_limit(key: str):
    now = time.time()
    recent = [t for t in _FORGOT_REQUESTS[key] if now - t < RATE_LIMIT_WINDOW_SEC]
    _FORGOT_REQUESTS[key] = recent
    if len(recent) >= FORGOT_LIMIT_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password reset requests. Please wait 15 minutes before trying again.",
        )
    _FORGOT_REQUESTS[key].append(now)


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


OTP_EXPIRE_MINUTES = 5
OTP_RESEND_COOLDOWN_SEC = 60
OTP_MAX_ATTEMPTS = 5
_OTP_LAST_SENT = {}


@router.post("/forgot-password/send-otp")
async def send_reset_otp(payload: ForgotPasswordRequest, request: Request):
    """Send a secure single-use 6-digit OTP (5-minute expiry) with resend rate limits."""
    email = payload.email.lower().strip()
    ip = request.client.host if request.client else "unknown"

    # Per-email 60-second resend cooldown
    now_ts = time.time()
    last_ts = _OTP_LAST_SENT.get(email, 0.0)
    wait_left = int(OTP_RESEND_COOLDOWN_SEC - (now_ts - last_ts))
    if wait_left > 0:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Please wait {wait_left} seconds before requesting another OTP. / "
                f"कृपया नया ओटीपी भेजने से पहले {wait_left} सेकंड प्रतीक्षा करें।"
            ),
        )

    _check_forgot_rate_limit(f"otp:{ip}:{email}")
    _check_forgot_rate_limit(f"otp_ip:{ip}")

    if not is_email_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Email service is not configured on the server. Please contact store admin (9009397520). / "
                "ईमेल सेवा सर्वर पर कॉन्फ़िगर नहीं है। कृपया एडमिन (9009397520) से संपर्क करें।"
            ),
        )

    generic_msg_en = "If this email is registered, a 6-digit OTP (valid for 5 minutes) has been sent. Please check your inbox."
    generic_msg_hi = "यदि यह ईमेल पंजीकृत है, तो 6 अंकों का ओटीपी (5 मिनट के लिए मान्य) भेज दिया गया है। कृपया अपना इनबॉक्स जांचें।"

    _OTP_LAST_SENT[email] = now_ts
    user = await db_manager.db["users"].find_one({"email": email})
    if not user:
        return {"message": f"{generic_msg_en} | {generic_msg_hi}", "cooldown_seconds": OTP_RESEND_COOLDOWN_SEC}

    otp_code = f"{secrets.randbelow(900000) + 100000}"
    otp_hash = _hash_reset_token(f"{email}:{otp_code}")
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=OTP_EXPIRE_MINUTES)

    otps_col = db_manager.db["password_reset_otps"]
    prev = await otps_col.find({"user_id": user["_id"], "used": False}).to_list(20)
    for old in prev:
        await otps_col.update_one({"_id": old["_id"]}, {"$set": {"used": True, "used_at": now.isoformat()}})

    otp_doc_id = uuid.uuid4().hex
    await otps_col.insert_one(
        {
            "_id": otp_doc_id,
            "user_id": user["_id"],
            "email": email,
            "otp_hash": otp_hash,
            "attempts": 0,
            "verified": False,
            "used": False,
            "used_at": None,
            "created_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
        }
    )

    try:
        await send_password_reset_otp_email(
            to_email=email,
            customer_name=user.get("name", ""),
            otp_code=otp_code,
        )
    except SMTPDeliveryError as exc:
        _OTP_LAST_SENT.pop(email, None)
        await otps_col.update_one({"_id": otp_doc_id}, {"$set": {"used": True, "used_at": utc_now_iso()}})
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=exc.user_message,
        ) from exc
    except Exception as exc:
        _OTP_LAST_SENT.pop(email, None)
        await otps_col.update_one({"_id": otp_doc_id}, {"$set": {"used": True, "used_at": utc_now_iso()}})
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "Failed to send OTP email via SMTP. Please check email settings or try again later. / "
                "ओटीपी ईमेल भेजने में समस्या आई। कृपया थोड़ी देर बाद प्रयास करें।"
            ),
        ) from exc

    return {"message": f"{generic_msg_en} | {generic_msg_hi}", "cooldown_seconds": OTP_RESEND_COOLDOWN_SEC}


async def _validate_otp_record(email: str, otp: str):
    otps_col = db_manager.db["password_reset_otps"]
    records = await otps_col.find({"email": email, "used": False}).sort("created_at", -1).to_list(5)
    if not records:
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired OTP. Please request a new OTP. / अमान्य या समाप्त ओटीपी। कृपया नया ओटीपी मंगाएं।",
        )
    rec = records[0]
    now = datetime.now(timezone.utc)
    try:
        exp = datetime.fromisoformat(str(rec["expires_at"]).replace("Z", "+00:00"))
    except Exception:
        exp = now - timedelta(seconds=1)

    if now > exp:
        await otps_col.update_one({"_id": rec["_id"]}, {"$set": {"used": True, "used_at": now.isoformat()}})
        raise HTTPException(
            status_code=400,
            detail="OTP has expired (5-minute limit). Please request a new OTP. / ओटीपी की 5 मिनट की समय-सीमा समाप्त हो गई है।",
        )

    if int(rec.get("attempts", 0)) >= OTP_MAX_ATTEMPTS:
        await otps_col.update_one({"_id": rec["_id"]}, {"$set": {"used": True, "used_at": now.isoformat()}})
        raise HTTPException(
            status_code=400,
            detail="Too many wrong OTP attempts. Please request a new OTP. / कई गलत प्रयासों के कारण यह ओटीपी अमान्य हो गया है।",
        )

    expected_hash = _hash_reset_token(f"{email}:{otp.strip()}")
    if expected_hash != rec.get("otp_hash"):
        new_attempts = int(rec.get("attempts", 0)) + 1
        upd = {"attempts": new_attempts}
        if new_attempts >= OTP_MAX_ATTEMPTS:
            upd["used"] = True
            upd["used_at"] = now.isoformat()
        await otps_col.update_one({"_id": rec["_id"]}, {"$set": upd})
        raise HTTPException(
            status_code=400,
            detail="Incorrect OTP. Please check your email and try again. / गलत ओटीपी। कृपया ईमेल देखकर पुनः प्रयास करें।",
        )
    return rec


@router.post("/forgot-password/verify-otp")
async def verify_reset_otp(payload: VerifyOtpRequest, request: Request):
    """Verify 6-digit OTP on backend before showing the New Password step."""
    email = payload.email.lower().strip()
    rec = await _validate_otp_record(email, payload.otp)
    await db_manager.db["password_reset_otps"].update_one(
        {"_id": rec["_id"]}, {"$set": {"verified": True}}
    )
    return {
        "verified": True,
        "message": "OTP verified! Now enter your new password. / ओटीपी सत्यापित हो गया! अब नया पासवर्ड बनाएं।",
    }


@router.post("/forgot-password/reset-with-otp")
async def reset_password_with_otp(payload: ResetPasswordWithOtpRequest, request: Request):
    """Verify single-use 5-min OTP, update password with bcrypt, and invalidate OTP."""
    email = payload.email.lower().strip()
    rec = await _validate_otp_record(email, payload.otp)
    now = datetime.now(timezone.utc)

    users_col = db_manager.db["users"]
    user = await users_col.find_one({"_id": rec["user_id"]})
    if not user:
        raise HTTPException(status_code=400, detail="Account not found. / खाता नहीं मिला।")

    await users_col.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": now.isoformat()}},
    )
    await db_manager.db["password_reset_otps"].update_one(
        {"_id": rec["_id"]},
        {"$set": {"used": True, "used_at": now.isoformat()}},
    )
    return {
        "message": "Password updated successfully! You can now sign in. / पासवर्ड सफलतापूर्वक बदल गया है! अब आप लॉगिन कर सकते हैं।"
    }


@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest, request: Request):
    """Issue a single-use 15-minute password reset link via SMTP.
    Prevents email enumeration and never exposes tokens in responses.
    """
    email = payload.email.lower().strip()
    ip = request.client.host if request.client else "unknown"
    _check_forgot_rate_limit(f"fp:{ip}:{email}")
    _check_forgot_rate_limit(f"fp_ip:{ip}")

    if not is_email_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Password reset email service is not configured on the server yet. "
                "Please contact the store administrator (9009397520)."
            ),
        )

    generic_msg = (
        "If an account is registered with this email address, a password reset link "
        "(valid for 15 minutes) has been sent. Please check your inbox and spam folder."
    )

    user = await db_manager.db["users"].find_one({"email": email})
    if not user:
        # Prevent email enumeration: return the exact same response
        return {"message": generic_msg}

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_reset_token(raw_token)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=RESET_TOKEN_EXPIRE_MINUTES)

    tokens_col = db_manager.db["password_reset_tokens"]
    # Invalidate any prior unused tokens for this user
    prev = await tokens_col.find({"user_id": user["_id"], "used": False}).to_list(20)
    for old in prev:
        await tokens_col.update_one(
            {"_id": old["_id"]},
            {"$set": {"used": True, "used_at": now.isoformat()}},
        )

    await tokens_col.insert_one(
        {
            "_id": uuid.uuid4().hex,
            "user_id": user["_id"],
            "email": email,
            "token_hash": token_hash,
            "used": False,
            "used_at": None,
            "created_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
        }
    )

    base = build_website_qr_url(str(request.base_url))
    reset_url = f"{base}/reset-password?token={raw_token}"
    try:
        await send_password_reset_email(
            to_email=email,
            customer_name=user.get("name", ""),
            reset_url=reset_url,
        )
    except SMTPDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=exc.user_message,
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to send password reset email right now. Please contact store support (9009397520).",
        ) from exc

    return {"message": generic_msg}


@router.post("/reset-password")
async def reset_password_confirm(payload: ResetPasswordConfirmRequest, request: Request):
    """Validate single-use 15-minute token, update password with bcrypt, and invalidate token."""
    ip = request.client.host if request.client else "unknown"
    _check_forgot_rate_limit(f"rp:{ip}")

    token_hash = _hash_reset_token(payload.token.strip())
    tokens_col = db_manager.db["password_reset_tokens"]
    rec = await tokens_col.find_one({"token_hash": token_hash})

    if not rec:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset link.")
    if rec.get("used"):
        raise HTTPException(status_code=400, detail="This password reset link has already been used. Please request a new one.")

    now = datetime.now(timezone.utc)
    try:
        exp = datetime.fromisoformat(str(rec["expires_at"]).replace("Z", "+00:00"))
    except Exception:
        exp = now - timedelta(seconds=1)
    if now > exp:
        await tokens_col.update_one({"_id": rec["_id"]}, {"$set": {"used": True, "used_at": now.isoformat()}})
        raise HTTPException(status_code=400, detail="This password reset link has expired (15-minute limit). Please request a new one.")

    users_col = db_manager.db["users"]
    user = await users_col.find_one({"_id": rec["user_id"]})
    if not user:
        raise HTTPException(status_code=400, detail="Account associated with this reset link was not found.")

    await users_col.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": now.isoformat()}},
    )
    await tokens_col.update_one(
        {"_id": rec["_id"]},
        {"$set": {"used": True, "used_at": now.isoformat()}},
    )
    return {"message": "Your password has been reset successfully. You can now sign in with your new password."}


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
