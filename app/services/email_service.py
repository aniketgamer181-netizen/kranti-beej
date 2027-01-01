"""Transactional SMTP Email Service for KRANTI BEEJ (Password Reset & Notifications).
Credentials are read strictly from environment variables (.env / Render Environment).
"""
import asyncio
import smtplib
from email.message import EmailMessage
from typing import Optional

from app.config import settings


def is_email_configured() -> bool:
    return bool(
        (settings.SMTP_HOST or "").strip()
        and (settings.SMTP_USERNAME or "").strip()
        and (settings.SMTP_PASSWORD or "").strip()
    )


def _send_smtp_sync(to_email: str, subject: str, text_body: str, html_body: Optional[str] = None):
    msg = EmailMessage()
    sender = (settings.SMTP_FROM_EMAIL or settings.SMTP_USERNAME).strip()
    msg["From"] = f"KRANTI BEEJ <{sender}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    port = int(settings.SMTP_PORT or 587)
    if port == 465:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, port, timeout=15) as server:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, port, timeout=15) as server:
            if settings.SMTP_USE_TLS:
                server.starttls()
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)


async def send_password_reset_otp_email(to_email: str, customer_name: str, otp_code: str):
    """Send a secure single-use 5-minute 6-digit OTP via SMTP."""
    if not is_email_configured():
        raise RuntimeError(
            "Email service is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, and SMTP_PASSWORD in environment variables."
        )

    subject = "KRANTI BEEJ Password Reset OTP (Valid for 5 Minutes)"
    text_body = (
        f"Namaste {customer_name or 'Customer'},\n\n"
        f"Your KRANTI BEEJ password reset OTP is: {otp_code}\n\n"
        f"यह ओटीपी केवल 5 मिनट के लिए मान्य है और एक ही बार उपयोग किया जा सकता है।\n"
        f"This OTP is valid for 5 minutes and can only be used once.\n"
        f"Do not share this OTP with anyone.\n\n"
        f"If you did not request a password reset, please ignore this email.\n\n"
        f"— KRANTI BEEJ (Kranti E Fasal Krishi Seva Kendra, District Rewa, Madhya Pradesh)\n"
        f"Contact: 9009397520"
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif;max-width:540px;margin:0 auto;padding:24px;background:#faf7f0;border:1px solid #e6dfd1;border-radius:14px;">
      <h2 style="color:#163829;margin:0 0 6px;">KRANTI BEEJ • क्रान्ति बीज</h2>
      <p style="color:#825b10;font-size:12px;margin:0 0 16px;font-weight:700;">Kranti E Fasal Krishi Seva Kendra, Rewa</p>
      <p style="color:#3d4841;font-size:14px;">Namaste <strong>{customer_name or 'Customer'}</strong>,</p>
      <p style="color:#3d4841;font-size:14px;">Use the OTP below to reset your KRANTI BEEJ account password (पासवर्ड रीसेट करने के लिए नीचे दिया गया ओटीपी दर्ज करें):</p>
      <div style="text-align:center;margin:20px 0;">
        <span style="display:inline-block;background:#163829;color:#f6dca2;font-size:28px;font-weight:800;letter-spacing:8px;padding:14px 28px;border-radius:12px;">{otp_code}</span>
      </div>
      <p style="color:#4f5b54;font-size:13px;"><strong>Valid for 5 minutes • Single-use only.</strong><br/>यह ओटीपी केवल 5 मिनट तक मान्य है। इसे किसी के साथ साझा न करें।</p>
      <hr style="border:none;border-top:1px solid #e6dfd1;margin:16px 0;" />
      <p style="color:#4f5b54;font-size:12px;margin:0;">If you did not request this reset, you can safely ignore this email. Contact: 9009397520</p>
    </div>
    """
    await asyncio.to_thread(_send_smtp_sync, to_email, subject, text_body, html_body)


async def send_password_reset_email(to_email: str, customer_name: str, reset_url: str):
    """Send a secure single-use 15-minute password reset link via SMTP."""
    if not is_email_configured():
        raise RuntimeError(
            "Email service is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, and SMTP_PASSWORD in environment variables."
        )

    subject = "Reset Your KRANTI BEEJ Password (Valid for 15 Minutes)"
    text_body = (
        f"Namaste {customer_name or 'Customer'},\n\n"
        f"We received a request to reset the password for your KRANTI BEEJ account.\n"
        f"Click the secure link below to set a new password (valid for 15 minutes, single-use):\n\n"
        f"{reset_url}\n\n"
        f"If you did not request a password reset, you can safely ignore this email.\n\n"
        f"— KRANTI BEEJ (Kranti E Fasal Krishi Seva Kendra, District Rewa, Madhya Pradesh)\n"
        f"Contact: 9009397520"
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px;background:#faf7f0;border:1px solid #e6dfd1;border-radius:14px;">
      <h2 style="color:#163829;margin:0 0 8px;">KRANTI BEEJ • क्रान्ति बीज</h2>
      <p style="color:#3d4841;font-size:14px;">Namaste <strong>{customer_name or 'Customer'}</strong>,</p>
      <p style="color:#3d4841;font-size:14px;">We received a request to reset your KRANTI BEEJ account password. This secure link expires in <strong>15 minutes</strong> and can only be used once.</p>
      <p style="margin:22px 0;">
        <a href="{reset_url}" style="display:inline-block;background:#163829;color:#ffffff;padding:12px 24px;border-radius:999px;text-decoration:none;font-weight:700;">Reset Password</a>
      </p>
      <p style="color:#4f5b54;font-size:12px;word-break:break-all;">Or copy and paste this link: {reset_url}</p>
      <hr style="border:none;border-top:1px solid #e6dfd1;margin:18px 0;" />
      <p style="color:#4f5b54;font-size:12px;margin:0;">If you did not request this reset, please ignore this email. Your existing password remains unchanged.<br/>Kranti E Fasal Krishi Seva Kendra, Rewa • 9009397520</p>
    </div>
    """
    await asyncio.to_thread(_send_smtp_sync, to_email, subject, text_body, html_body)
