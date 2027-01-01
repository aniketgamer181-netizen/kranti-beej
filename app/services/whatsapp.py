"""WhatsApp order notification service.
Uses official Meta WhatsApp Business Cloud API when configured in .env;
otherwise provides a verified WhatsApp click-to-chat fallback and NEVER claims
an automated message was sent.
"""
import asyncio
import json
import urllib.parse
import urllib.request
from typing import Any, Dict

from app.config import settings


def format_order_whatsapp_message(order: Dict[str, Any], kind: str = "new_request") -> str:
    items_lines = "\n".join(
        f"• {i.get('name_en', '')} ({i.get('unit', '')}) × {i.get('quantity', 1)}"
        for i in order.get("items", [])
    )
    if kind == "confirmed":
        return (
            f"Namaste {order.get('customer_name', '')},\n"
            f"Your KRANTI BEEJ order {order.get('order_code', '')} has been CONFIRMED by Kranti E Fasal Krishi Seva Kendra, Rewa.\n"
            f"Items:\n{items_lines}\n"
            f"Total: ₹{order.get('subtotal', 0)}\n"
            f"Store Contact: 9009397520"
        )
    return (
        f"New Order Request — KRANTI BEEJ\n"
        f"Order ID: {order.get('order_code', '')}\n"
        f"Customer: {order.get('customer_name', '')}\n"
        f"Phone: {order.get('customer_phone', '')}\n"
        f"Fulfillment: {order.get('fulfillment_type', 'store_pickup')}\n"
        f"Address: {order.get('delivery_address', '')}\n"
        f"Items:\n{items_lines}\n"
        f"Estimated Subtotal: ₹{order.get('subtotal', 0)}\n"
        f"Status: Pending Shopkeeper Acceptance"
    )


def build_click_to_chat_url(phone_digits: str, message: str) -> str:
    clean = "".join(ch for ch in str(phone_digits) if ch.isdigit())
    if len(clean) == 10:
        clean = "91" + clean
    return f"https://wa.me/{clean}?text={urllib.parse.quote(message)}"


def _send_cloud_api(to_phone: str, body_text: str) -> Dict[str, Any]:
    url = f"https://graph.facebook.com/v20.0/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to_phone,
        "type": "text",
        "text": {"body": body_text},
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {settings.WHATSAPP_API_TOKEN}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def notify_shopkeeper_new_order(order: Dict[str, Any], shop_whatsapp: str = "919009397520") -> Dict[str, Any]:
    target = settings.WHATSAPP_SHOPKEEPER_NUMBER or shop_whatsapp or "919009397520"
    msg = format_order_whatsapp_message(order, kind="new_request")
    fallback_url = build_click_to_chat_url(target, msg)

    if settings.WHATSAPP_API_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID:
        try:
            resp = await asyncio.to_thread(_send_cloud_api, target, msg)
            return {
                "automated_sent": True,
                "mode": "whatsapp_business_api",
                "provider_response_id": (resp.get("messages") or [{}])[0].get("id"),
                "click_to_chat_url": fallback_url,
                "message": "Automated WhatsApp notification delivered to shopkeeper.",
            }
        except Exception as exc:
            return {
                "automated_sent": False,
                "mode": "click_to_chat_fallback",
                "error": str(exc),
                "click_to_chat_url": fallback_url,
                "message": "Automated WhatsApp API call failed. Use the WhatsApp click-to-chat button to send manually.",
            }

    return {
        "automated_sent": False,
        "mode": "click_to_chat_fallback",
        "click_to_chat_url": fallback_url,
        "message": "WhatsApp Business API is not configured. Use the WhatsApp click-to-chat button to send order details.",
    }


async def notify_customer_order_confirmed(order: Dict[str, Any]) -> Dict[str, Any]:
    phone = "".join(ch for ch in str(order.get("customer_phone", "")) if ch.isdigit())
    if len(phone) == 10:
        phone = "91" + phone
    msg = format_order_whatsapp_message(order, kind="confirmed")
    fallback_url = build_click_to_chat_url(phone, msg)

    if settings.WHATSAPP_API_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID and phone:
        try:
            resp = await asyncio.to_thread(_send_cloud_api, phone, msg)
            return {
                "automated_sent": True,
                "mode": "whatsapp_business_api",
                "provider_response_id": (resp.get("messages") or [{}])[0].get("id"),
                "click_to_chat_url": fallback_url,
            }
        except Exception as exc:
            return {
                "automated_sent": False,
                "mode": "click_to_chat_fallback",
                "error": str(exc),
                "click_to_chat_url": fallback_url,
            }

    return {
        "automated_sent": False,
        "mode": "click_to_chat_fallback",
        "click_to_chat_url": fallback_url,
    }
