"""End-to-End Security Verification for KRANTI BEEJ Forgot Password & Reset Password Flow."""
import asyncio
import hashlib
import json
import secrets
import sys
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import db_manager

BASE = "http://127.0.0.1:8000"


def req(path, method="GET", body=None, token=None):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(
        BASE + path,
        data=(json.dumps(body).encode("utf-8") if body is not None else None),
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "json" in ctype else raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


async def main():
    await db_manager.connect()

    # 1. UI checks: /login has Forgot Password link & form; /reset-password has New/Confirm + Show/Hide
    st, login_html = req("/login")
    assert st == 200 and "Forgot Password?" in login_html and "forgotPasswordForm" in login_html
    st, rp_html = req("/reset-password")
    assert st == 200 and "rpNewPassword" in rp_html and "rpConfirmPassword" in rp_html and "data-toggle-pass" in rp_html
    print("[PASS] 1. /login Forgot Password link & /reset-password UI (Show/Hide) verified (200 OK)")

    # 2. Unconfigured SMTP -> HTTP 503 with clear error & NO token exposed
    st, fp_res = req("/api/auth/forgot-password", "POST", {"email": "nobody@example.com"})
    assert st == 503 and "not configured" in fp_res.get("detail", "").lower() and "token" not in str(fp_res).lower()
    print("[PASS] 2. Unconfigured SMTP returns clear 503 error & never exposes reset tokens")

    # 3. Register temporary test customer in MongoDB Atlas
    email = f"reset_test_{uuid.uuid4().hex[:6]}@example.com"
    old_pass = "OldPass123"
    new_pass = "NewStrong99"
    st, reg = req("/api/auth/register", "POST", {
        "name": "Reset Test Farmer",
        "email": email,
        "phone": "9876543210",
        "password": old_pass,
        "address": "Rewa, MP",
    })
    assert st == 201
    user_id = reg["user"]["id"]

    tokens_col = db_manager.db["password_reset_tokens"]
    created_token_ids = []
    try:
        # 4. Weak password & mismatch validation (422)
        st, _ = req("/api/auth/reset-password", "POST", {
            "token": "a" * 32, "new_password": "weak", "confirm_password": "weak",
        })
        assert st == 422
        st, _ = req("/api/auth/reset-password", "POST", {
            "token": "a" * 32, "new_password": "NewStrong99", "confirm_password": "Different99",
        })
        assert st == 422
        print("[PASS] 3. Password strength & confirm-match validation enforced (422)")

        # 5. Insert a valid 15-min hashed token & test successful reset
        raw_valid = secrets.token_urlsafe(32)
        tid_valid = uuid.uuid4().hex
        created_token_ids.append(tid_valid)
        now = datetime.now(timezone.utc)
        await tokens_col.insert_one({
            "_id": tid_valid,
            "user_id": user_id,
            "email": email,
            "token_hash": hashlib.sha256(raw_valid.encode("utf-8")).hexdigest(),
            "used": False,
            "used_at": None,
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=15)).isoformat(),
        })

        st, ok_res = req("/api/auth/reset-password", "POST", {
            "token": raw_valid, "new_password": new_pass, "confirm_password": new_pass,
        })
        assert st == 200 and old_pass not in str(ok_res)
        # Old password must fail, new password must succeed
        st_old, _ = req("/api/auth/login", "POST", {"email": email, "password": old_pass})
        assert st_old == 401
        st_new, _ = req("/api/auth/login", "POST", {"email": email, "password": new_pass})
        assert st_new == 200
        print("[PASS] 4. Valid 15-min token reset password cleanly (old password rejected, new password works)")

        # 6. Already-used token MUST be rejected (400)
        st_used, used_res = req("/api/auth/reset-password", "POST", {
            "token": raw_valid, "new_password": "AnotherPass99", "confirm_password": "AnotherPass99",
        })
        assert st_used == 400 and "already been used" in used_res.get("detail", "").lower()
        print("[PASS] 5. Already-used token strictly rejected (400)")

        # 7. Expired token (> 15 min) MUST be rejected (400)
        raw_exp = secrets.token_urlsafe(32)
        tid_exp = uuid.uuid4().hex
        created_token_ids.append(tid_exp)
        await tokens_col.insert_one({
            "_id": tid_exp,
            "user_id": user_id,
            "email": email,
            "token_hash": hashlib.sha256(raw_exp.encode("utf-8")).hexdigest(),
            "used": False,
            "used_at": None,
            "created_at": (now - timedelta(minutes=20)).isoformat(),
            "expires_at": (now - timedelta(minutes=5)).isoformat(),
        })
        st_exp, exp_res = req("/api/auth/reset-password", "POST", {
            "token": raw_exp, "new_password": "AnotherPass99", "confirm_password": "AnotherPass99",
        })
        assert st_exp == 400 and "expired" in exp_res.get("detail", "").lower()
        print("[PASS] 6. Expired (>15 min) token strictly rejected (400)")

        # 8. Rate limiting on forgot-password (5 requests allowed, 6th returns 429)
        rl_hit = False
        for _ in range(7):
            st_rl, _ = req("/api/auth/forgot-password", "POST", {"email": email})
            if st_rl == 429:
                rl_hit = True
                break
        assert rl_hit, "Expected HTTP 429 rate limit on forgot-password!"
        print("[PASS] 7. Forgot-password rate limiting triggered (429 Too Many Requests)")
    finally:
        await db_manager.db["users"].delete_one({"_id": user_id})
        for tid in created_token_ids:
            await tokens_col.delete_one({"_id": tid})
        await db_manager.close()

    print("\nALL FORGOT PASSWORD & RESET SECURITY TESTS PASSED!")


if __name__ == "__main__":
    asyncio.run(main())
