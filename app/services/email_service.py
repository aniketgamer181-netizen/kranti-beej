"""Transactional SMTP Email Service for KRANTI BEEJ (Password Reset & Notifications).
Credentials are read strictly from environment variables (.env / Render Environment).
Never logs passwords, API keys, OTP codes, or email secrets.
"""
import asyncio
import logging
import smtplib
import socket
import ssl
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any, Dict, Optional

from app.config import settings

logger = logging.getLogger("kranti_beej.smtp")


class SMTPDeliveryError(RuntimeError):
    """Structured SMTP error with safe, actionable user/admin messaging (never contains secrets)."""

    def __init__(self, stage: str, code: Optional[int], reason: str, user_message: str):
        super().__init__(reason)
        self.stage = stage
        self.code = code
        self.reason = reason
        self.user_message = user_message


def _get_smtp_config() -> Dict[str, Any]:
    host = (settings.SMTP_HOST or "").strip()
    port = int(settings.SMTP_PORT or 587)
    username = (settings.SMTP_USERNAME or "").strip()
    password = (settings.SMTP_PASSWORD or "").strip()
    # Google displays 16-char App Passwords as "xxxx xxxx xxxx xxxx" — normalize spaces safely for Gmail
    if host.lower() == "smtp.gmail.com" and " " in password and len(password.replace(" ", "")) == 16:
        password = password.replace(" ", "")
    raw_from = (settings.SMTP_FROM or settings.SMTP_FROM_EMAIL or username).strip()
    use_tls = bool(settings.SMTP_USE_TLS)
    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "raw_from": raw_from,
        "use_tls": use_tls,
    }


def is_email_configured() -> bool:
    cfg = _get_smtp_config()
    return bool(cfg["host"] and cfg["username"] and cfg["password"])


def get_smtp_diagnostics() -> Dict[str, Any]:
    """Safe, secret-free status snapshot of SMTP configuration for troubleshooting."""
    cfg = _get_smtp_config()
    _, from_addr = parseaddr(cfg["raw_from"])
    sender_addr = from_addr or cfg["raw_from"]
    warnings = []
    if not cfg["host"]:
        warnings.append("SMTP_HOST is missing.")
    if not cfg["username"]:
        warnings.append("SMTP_USERNAME is missing.")
    elif not cfg["username"].isascii():
        warnings.append("SMTP_USERNAME contains non-ASCII characters; SMTP login requires an ASCII username/email.")
    if not cfg["password"]:
        warnings.append("SMTP_PASSWORD is missing.")
    elif not cfg["password"].isascii():
        warnings.append("SMTP_PASSWORD contains non-ASCII characters.")
    elif cfg["host"].lower() == "smtp.gmail.com" and len(cfg["password"]) != 16:
        warnings.append(
            f"Gmail SMTP requires a 16-character Google App Password (current length: {len(cfg['password'])})."
        )
    if not sender_addr or "@" not in sender_addr:
        warnings.append("SMTP_FROM / SMTP_FROM_EMAIL is missing or not a valid email address.")

    return {
        "configured": is_email_configured(),
        "smtp_host": cfg["host"] or None,
        "smtp_port": cfg["port"],
        "tls_mode": "SMTP_SSL" if cfg["port"] == 465 else ("STARTTLS" if cfg["use_tls"] else "PLAIN"),
        "smtp_username_set": bool(cfg["username"]),
        "smtp_username_ascii": cfg["username"].isascii() if cfg["username"] else False,
        "smtp_password_set": bool(cfg["password"]),
        "smtp_from_set": bool((settings.SMTP_FROM or settings.SMTP_FROM_EMAIL or "").strip()),
        "sender_domain": sender_addr.split("@", 1)[1] if "@" in sender_addr else None,
        "warnings": warnings,
    }


def _mask_recipient(email: str) -> str:
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    return f"{local[:1]}***@{domain}"


def _format_from_header(raw_from: str) -> str:
    if "<" in raw_from and ">" in raw_from:
        return raw_from
    return f"KRANTI BEEJ <{raw_from}>"


def _send_smtp_sync(to_email: str, subject: str, text_body: str, html_body: Optional[str] = None):
    cfg = _get_smtp_config()
    host = cfg["host"]
    port = cfg["port"]
    username = cfg["username"]
    password = cfg["password"]
    raw_from = cfg["raw_from"]
    use_tls = cfg["use_tls"]
    tls_mode = "SMTP_SSL" if port == 465 else ("STARTTLS" if use_tls else "PLAIN")
    masked_to = _mask_recipient(to_email)

    if not username.isascii() or not password.isascii():
        logger.error(
            "SMTP config error before connect: host=%s port=%s mode=%s reason=non_ascii_credentials username_ascii=%s password_ascii=%s",
            host,
            port,
            tls_mode,
            username.isascii(),
            password.isascii(),
        )
        raise SMTPDeliveryError(
            stage="config",
            code=None,
            reason="SMTP credentials contain non-ASCII characters.",
            user_message=(
                "Email service configuration error on server (invalid SMTP username/credentials format). "
                "Please contact store admin (9009397520). / "
                "सर्वर पर ईमेल कॉन्फ़िगरेशन में त्रुटि है। कृपया एडमिन (9009397520) से संपर्क करें।"
            ),
        )

    _, parsed_from = parseaddr(raw_from)
    if not parsed_from or "@" not in parsed_from:
        logger.error(
            "SMTP config error before connect: host=%s port=%s mode=%s reason=invalid_sender_address",
            host,
            port,
            tls_mode,
        )
        raise SMTPDeliveryError(
            stage="config",
            code=None,
            reason="SMTP_FROM / SMTP_FROM_EMAIL is not a valid email address.",
            user_message=(
                "Email sender address is not properly configured on the server. Please contact store admin (9009397520). / "
                "सर्वर पर प्रेषक ईमेल पता सही से कॉन्फ़िगर नहीं है। कृपया एडमिन (9009397520) से संपर्क करें।"
            ),
        )

    msg = EmailMessage()
    msg["From"] = _format_from_header(raw_from)
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    ssl_ctx = ssl.create_default_context()
    stage = "connect"
    try:
        logger.info("SMTP attempting delivery: host=%s port=%s mode=%s to=%s", host, port, tls_mode, masked_to)
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20, context=ssl_ctx) as server:
                stage = "ehlo"
                server.ehlo()
                stage = "auth"
                server.login(username, password)
                stage = "send"
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as server:
                stage = "ehlo"
                server.ehlo()
                if use_tls:
                    stage = "starttls"
                    server.starttls(context=ssl_ctx)
                    server.ehlo()
                stage = "auth"
                server.login(username, password)
                stage = "send"
                server.send_message(msg)
        logger.info("SMTP delivery succeeded: host=%s port=%s mode=%s to=%s", host, port, tls_mode, masked_to)
    except smtplib.SMTPAuthenticationError as exc:
        logger.error(
            "SMTP authentication failed: host=%s port=%s mode=%s stage=%s smtp_code=%s",
            host,
            port,
            tls_mode,
            stage,
            exc.smtp_code,
        )
        raise SMTPDeliveryError(
            stage="auth",
            code=exc.smtp_code,
            reason=f"SMTP authentication rejected (code {exc.smtp_code}).",
            user_message=(
                "Email authentication failed on the server. Please verify SMTP username/app password or contact admin (9009397520). / "
                "ईमेल सर्वर प्रमाणीकरण विफल रहा। कृपया एडमिन (9009397520) से संपर्क करें।"
            ),
        ) from exc
    except smtplib.SMTPSenderRefused as exc:
        logger.error(
            "SMTP sender refused: host=%s port=%s mode=%s stage=%s smtp_code=%s",
            host,
            port,
            tls_mode,
            stage,
            exc.smtp_code,
        )
        raise SMTPDeliveryError(
            stage="send",
            code=exc.smtp_code,
            reason=f"SMTP sender address rejected by provider (code {exc.smtp_code}).",
            user_message=(
                "Sender email address is not verified with the email provider. Please contact admin (9009397520). / "
                "प्रेषक ईमेल पता ईमेल प्रदाता से सत्यापित नहीं है। कृपया एडमिन (9009397520) से संपर्क करें।"
            ),
        ) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        logger.error(
            "SMTP recipient refused: host=%s port=%s mode=%s stage=%s to=%s",
            host,
            port,
            tls_mode,
            stage,
            masked_to,
        )
        raise SMTPDeliveryError(
            stage="send",
            code=550,
            reason="Recipient address rejected by SMTP server.",
            user_message=(
                "Could not deliver OTP to this email address. Please verify your email and try again. / "
                "इस ईमेल पते पर ओटीपी नहीं भेजा जा सका। कृपया अपना ईमेल जांचें और पुनः प्रयास करें।"
            ),
        ) from exc
    except (socket.timeout, TimeoutError, ConnectionRefusedError, socket.gaierror, OSError) as exc:
        logger.error(
            "SMTP connection error: host=%s port=%s mode=%s stage=%s error_type=%s",
            host,
            port,
            tls_mode,
            stage,
            type(exc).__name__,
        )
        raise SMTPDeliveryError(
            stage=stage,
            code=None,
            reason=f"SMTP network/connection failure during {stage} ({type(exc).__name__}).",
            user_message=(
                "Could not connect to the email server right now. Please try again shortly or contact admin (9009397520). / "
                "ईमेल सर्वर से संपर्क नहीं हो पा रहा है। कृपया थोड़ी देर बाद प्रयास करें या 9009397520 पर संपर्क करें।"
            ),
        ) from exc
    except smtplib.SMTPException as exc:
        smtp_code = getattr(exc, "smtp_code", None)
        logger.error(
            "SMTP protocol error: host=%s port=%s mode=%s stage=%s error_type=%s smtp_code=%s",
            host,
            port,
            tls_mode,
            stage,
            type(exc).__name__,
            smtp_code,
        )
        raise SMTPDeliveryError(
            stage=stage,
            code=smtp_code,
            reason=f"SMTP error during {stage} ({type(exc).__name__}).",
            user_message=(
                "Failed to send OTP email via SMTP. Please try again later or contact store admin (9009397520). / "
                "ओटीपी ईमेल भेजने में समस्या आई। कृपया थोड़ी देर बाद प्रयास करें।"
            ),
        ) from exc


async def send_password_reset_otp_email(to_email: str, customer_name: str, otp_code: str):
    """Send a secure single-use 5-minute 6-digit OTP via SMTP."""
    if not is_email_configured():
        raise SMTPDeliveryError(
            stage="config",
            code=None,
            reason="Email service is not configured.",
            user_message=(
                "Email service is not configured on the server. Please contact store admin (9009397520). / "
                "ईमेल सेवा सर्वर पर कॉन्फ़िगर नहीं है। कृपया एडमिन (9009397520) से संपर्क करें।"
            ),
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
        raise SMTPDeliveryError(
            stage="config",
            code=None,
            reason="Email service is not configured.",
            user_message=(
                "Email service is not configured on the server. Please contact store admin (9009397520). / "
                "ईमेल सेवा सर्वर पर कॉन्फ़िगर नहीं है। कृपया एडमिन (9009397520) से संपर्क करें।"
            ),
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
