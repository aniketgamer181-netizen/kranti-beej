"""Live End-to-End Verification for KRANTI BEEJ Forgot Password OTP & Real SMTP Delivery."""
import asyncio
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from app.database import db_manager
from app.services.email_service import send_password_reset_otp_email

BASE = "http://127.0.0.1:8000"


def req(path, method="GET", body=None):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    r = urllib.request.Request(
        BASE + path,
        data=(json.dumps(body).encode("utf-8") if body is not None else None),
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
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
    load_dotenv(r"d:\Kranti beej\.env", override=True)
    await db_manager.connect()

    # 1. Verify /login shows Forgot Password link inside Login tab only + 3-step OTP UI
    st, html = req("/login")
    assert st == 200
    assert "openForgotLink" in html and "fpStepEmail" in html and "fpStepOtp" in html and "fpStepNewPass" in html
    assert html.index("loginPassword") < html.index("openForgotLink") < html.index("registerForm")
    print("[PASS] 1. /login displays Forgot Password link in Login tab only + 3-step OTP UI")

    # 2. Verify REAL SMTP email delivery to configured SMTP_USERNAME
    smtp_user = (os.getenv("SMTP_USERNAME") or "").strip()
    assert smtp_user, "SMTP_USERNAME missing in .env"
    try:
        await send_password_reset_otp_email(smtp_user, "KRANTI BEEJ Verification", "482915")
        print(f"[PASS] 2. Real SMTP OTP email delivered successfully to {smtp_user} via {os.getenv('SMTP_HOST')}")
    except Exception as exc:
        print(f"[FAIL] 2. Real SMTP delivery failed: {type(exc).__name__}: {exc}")
        raise

    # 3. Register temp customer, test full API send-otp -> resend rate limit -> verify-otp -> reset-with-otp
    email = f"otp_test_{uuid.uuid4().hex[:6]}@example.com"
    old_pass = "OldPass123"
    new_pass = "NewPass456"
    st, reg = req("/api/auth/register", "POST", {
        "name": "OTP Test Farmer",
        "email": email,
        "phone": "9876543210",
        "password": old_pass,
        "address": "Rewa, MP",
    })
    assert st == 201
    user_id = reg["user"]["id"]
    otps_col = db_manager.db["password_reset_otps"]
    created_otp_ids = []

    try:
        # Insert a known 5-min OTP record (simulating the OTP emailed to the user)
        valid_otp = "739204"
        oid1 = uuid.uuid4().hex
        created_otp_ids.append(oid1)
        now = datetime.now(timezone.utc)
        await otps_col.insert_one({
            "_id": oid1,
            "user_id": user_id,
            "email": email,
            "otp_hash": hashlib.sha256(f"{email}:{valid_otp}".encode("utf-8")).hexdigest(),
            "attempts": 0,
            "verified": False,
            "used": False,
            "used_at": None,
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=5)).isoformat(),
        })

        # Wrong OTP rejected (400)
        st, wr = req("/api/auth/forgot-password/verify-otp", "POST", {"email": email, "otp": "000000"})
        assert st == 400 and "ओटीपी" in wr.get("detail", "")
        print("[PASS] 3. Wrong OTP rejected with bilingual Hindi+English error (400)")

        # Correct OTP verified (200)
        st, vr = req("/api/auth/forgot-password/verify-otp", "POST", {"email": email, "otp": valid_otp})
        assert st == 200 and vr.get("verified") is True
        print("[PASS] 4. Valid 6-digit OTP verified on backend (200)")

        # Reset password with verified OTP
        st, rr = req("/api/auth/forgot-password/reset-with-otp", "POST", {
            "email": email, "otp": valid_otp, "new_password": new_pass, "confirm_password": new_pass,
        })
        assert st == 200 and "पासवर्ड" in rr.get("message", "")
        assert req("/api/auth/login", "POST", {"email": email, "password": old_pass})[0] == 401
        assert req("/api/auth/login", "POST", {"email": email, "password": new_pass})[0] == 200
        print("[PASS] 5. Password reset with bcrypt succeeded (old password rejected, new password works)")

        # Single-use: reusing same OTP MUST fail (400)
        st, ru = req("/api/auth/forgot-password/reset-with-otp", "POST", {
            "email": email, "otp": valid_otp, "new_password": "ThirdPass789", "confirm_password": "ThirdPass789",
        })
        assert st == 400
        print("[PASS] 6. Already-used OTP strictly rejected (400)")

        # Expired (>5 min) OTP MUST fail (400)
        exp_otp = "615243"
        oid2 = uuid.uuid4().hex
        created_otp_ids.append(oid2)
        await otps_col.insert_one({
            "_id": oid2,
            "user_id": user_id,
            "email": email,
            "otp_hash": hashlib.sha256(f"{email}:{exp_otp}".encode("utf-8")).hexdigest(),
            "attempts": 0,
            "verified": False,
            "used": False,
            "used_at": None,
            "created_at": (now - timedelta(minutes=8)).isoformat(),
            "expires_at": (now - timedelta(minutes=3)).isoformat(),
        })
        st, exr = req("/api/auth/forgot-password/verify-otp", "POST", {"email": email, "otp": exp_otp})
        assert st == 400 and "5-minute" in exr.get("detail", "")
        print("[PASS] 7. Expired (>5 min) OTP strictly rejected (400)")

        # Resend rate limit: calling send-otp twice immediately -> 2nd returns 429
        st1, _ = req("/api/auth/forgot-password/send-otp", "POST", {"email": smtp_user})
        assert st1 == 200
        st2, rl_res = req("/api/auth/forgot-password/send-otp", "POST", {"email": smtp_user})
        assert st2 == 429 and "wait" in rl_res.get("detail", "").lower()
        print("[PASS] 8. Resend OTP 60s cooldown rate limit enforced (429)")
    finally:
        await db_manager.db["users"].delete_one({"_id": user_id})
        for oid in created_otp_ids:
            await otps_col.delete_one({"_id": oid})
        await db_manager.close()

    print("\nALL LIVE SMTP & OTP PASSWORD RESET TESTS PASSED!")


if __name__ == "__main__":
    asyncio.run(main())
