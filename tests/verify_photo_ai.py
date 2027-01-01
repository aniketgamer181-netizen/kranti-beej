"""Verification for KRANTI BEEJ Action-Oriented Crop Photo Analysis & Chemical Safety Gate."""
import asyncio
import io
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image
from app.database import db_manager
from app.services.ai_assistant import _find_verified_label_products


def test_http_photo_upload():
    buf = io.BytesIO()
    Image.new("RGB", (120, 120), (60, 140, 60)).save(buf, format="JPEG")
    img_bytes = buf.getvalue()

    boundary = "----KBBoundary99"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="language"\r\n\r\nhi\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="crop"\r\n\r\nधान\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="message"\r\n\r\nपत्तियों पर पीले धब्बे हैं\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="leaf.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode("utf-8"),
        img_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(
        "http://127.0.0.1:8000/api/ai/analyze-image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        assert resp.status == 200
        res = json.loads(resp.read().decode("utf-8"))

    required_keys = [
        "possible_problem",
        "confidence",
        "confidence_label",
        "next_steps",
        "expert_confirmation_needed",
        "expert_advice",
        "matched_products",
        "no_product_reason",
        "whatsapp_url",
        "safety_notice",
    ]
    for k in required_keys:
        assert k in res, f"Missing key: {k}"

    assert res["confidence"] == "low"
    assert res["expert_confirmation_needed"] is True
    assert res["matched_products"] == []
    assert len(res["next_steps"]) >= 3
    assert "wa.me/" in res["whatsapp_url"]
    print("[PASS] 1. Crop photo upload returns all 8 action-oriented Hindi fields & blocks chemical guesses when uncertain")


async def test_chemical_safety_gate():
    await db_manager.connect()
    prod_id = "tmp-verified-label-chem"
    await db_manager.db["products"].insert_one(
        {
            "_id": prod_id,
            "slug": prod_id,
            "name_en": "Verified Label Crop Protection",
            "name_hi": "सत्यापित लेबल फसल सुरक्षा",
            "category_slug": "fungicides",
            "brand": "VerifiedStoreBrand",
            "price": 450,
            "discount_percent": 0,
            "unit": "250 ml",
            "stock": 12,
            "availability": "in_stock",
            "is_active": True,
            "is_demo": False,
            "suitable_crops": ["Paddy"],
            "approved_label_problems": ["Leaf Blight"],
            "label_instructions": "Use strictly as printed on official manufacturer label.",
            "safety_precautions": "Wear gloves and mask.",
        }
    )
    try:
        # Uncertain (low/medium) -> MUST return []
        assert await _find_verified_label_products("Leaf Blight", "Paddy", "low", True, "en") == []
        assert await _find_verified_label_products("Leaf Blight", "Paddy", "medium", True, "en") == []
        # Unmatched problem -> MUST return []
        assert await _find_verified_label_products("Stem Borer", "Paddy", "high", False, "en") == []
        # High confidence + confirmed + approved label match -> returns exact store product with verified label
        matched = await _find_verified_label_products("Leaf Blight", "Paddy", "high", False, "hi")
        assert len(matched) == 1
        assert matched[0]["id"] == prod_id
        assert "official manufacturer label" in matched[0]["label_instructions"]
        assert matched[0]["why_matches"]
        print("[PASS] 2. Strict chemical safety gate blocks uncertain/unmatched products & returns only approved label matches")
    finally:
        await db_manager.db["products"].delete_one({"_id": prod_id})


if __name__ == "__main__":
    test_http_photo_upload()
    asyncio.run(test_chemical_safety_gate())
    print("\nALL CROP PHOTO ACTION REPORT & SAFETY GATE TESTS PASSED!")
