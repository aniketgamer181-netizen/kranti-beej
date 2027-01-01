"""End-to-end verification for KRANTI BEEJ AI Smart Product Recommendation System."""
import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def req(path, method="GET", body=None, token=None):
    headers = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "application/json" in ctype else raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        return e.code, raw


def main():
    # 1. Verify /ai-assistant renders Smart Product Recommendation UI
    st, html = req("/ai-assistant")
    assert st == 200 and "aiRecommendForm" in html and "compareBar" in html
    print("[PASS] 1. /ai-assistant renders Smart Product Finder & Comparison UI")

    # 2. Empty DB test: must return 0 recommendations and NEVER invent products
    st, empty_rec = req("/api/ai/recommend", "POST", {
        "language": "en",
        "crop": "Paddy",
        "location": "District Rewa, Madhya Pradesh",
        "requirement": "paddy",
        "crop_stage": "sowing",
        "budget_max": 1000,
    })
    assert st == 200 and empty_rec["count"] == 0 and len(empty_rec["recommendations"]) == 0
    print("[PASS] 2. Empty store returns 0 recommendations (zero invented products)")

    # 3. Admin login & add 3 test products (Available Seed, Out-of-Stock Seed, Available Fertilizer)
    st, adm = req("/api/auth/admin-login", "POST", {
        "email": "admin@krantibeej.in",
        "password": "KrantiAdmin@2027",
    })
    assert st == 200
    adm_token = adm["access_token"]

    created_ids = []
    try:
        st, p_avail = req("/api/admin/products", "POST", {
            "name_en": "Test In-Stock Paddy Seed",
            "name_hi": "परीक्षण उपलब्ध धान बीज",
            "category_slug": "paddy-seeds",
            "brand": "Store Verified Brand",
            "price": 850,
            "discount_percent": 0,
            "unit": "5 kg",
            "stock": 15,
            "availability": "in_stock",
            "suitable_crops": ["Paddy"],
            "crop_stages": ["sowing"],
        }, token=adm_token)
        assert st == 201
        created_ids.append(p_avail["id"])

        st, p_oos = req("/api/admin/products", "POST", {
            "name_en": "Test Out-Of-Stock Paddy Seed",
            "name_hi": "परीक्षण अनुपलब्ध धान बीज",
            "category_slug": "paddy-seeds",
            "brand": "Store Verified Brand",
            "price": 700,
            "discount_percent": 0,
            "unit": "5 kg",
            "stock": 0,
            "availability": "out_of_stock",
            "suitable_crops": ["Paddy"],
            "crop_stages": ["sowing"],
        }, token=adm_token)
        assert st == 201
        created_ids.append(p_oos["id"])

        st, p_fert = req("/api/admin/products", "POST", {
            "name_en": "Test Soil Fertilizer Pack",
            "name_hi": "परीक्षण फसल खाद पैक",
            "category_slug": "fertilizers",
            "brand": "Store Verified Brand",
            "price": 1200,
            "discount_percent": 0,
            "unit": "50 kg",
            "stock": 10,
            "availability": "in_stock",
            "suitable_crops": ["Paddy", "Wheat"],
            "crop_stages": ["sowing", "vegetative"],
            "label_instructions": "",
        }, token=adm_token)
        assert st == 201
        created_ids.append(p_fert["id"])

        # 4. Hindi recommendation with budget=1000: MUST return only p_avail, NEVER p_oos or over-budget p_fert
        st, rec_hi = req("/api/ai/recommend", "POST", {
            "language": "hi",
            "crop": "Paddy",
            "location": "रीवा, मध्य प्रदेश",
            "requirement": "paddy",
            "crop_stage": "sowing",
            "budget_max": 1000,
        })
        assert st == 200 and rec_hi["count"] == 1
        rec_ids = [r["id"] for r in rec_hi["recommendations"]]
        assert p_avail["id"] in rec_ids
        assert p_oos["id"] not in rec_ids, "Out-of-stock product must NEVER be recommended!"
        assert p_fert["id"] not in rec_ids, "Over-budget product must not be recommended!"
        r0 = rec_hi["recommendations"][0]
        assert r0["final_price"] == 850 and r0["stock"] == 15 and len(r0["why_recommended"]) >= 2
        print("[PASS] 3. Hindi recommendation returns only in-stock, within-budget DB product with clear explanation")

        # 5. Regulated input (fertilizer) must enforce verified-label safety notice (no invented dosage)
        st, rec_fert = req("/api/ai/recommend", "POST", {
            "language": "en",
            "crop": "Wheat",
            "location": "District Rewa, Madhya Pradesh",
            "requirement": "fertilizers",
            "crop_stage": "vegetative",
        })
        assert st == 200 and rec_fert["count"] == 1
        rf = rec_fert["recommendations"][0]
        assert rf["id"] == p_fert["id"] and "product-label" in rf["label_instructions"].lower()
        print("[PASS] 4. Fertilizer recommendation enforces verified product-label safety guidance (no invented dosage)")

        # 6. Complete Order Flow from recommended product
        st, ord_res = req("/api/orders", "POST", {
            "customer_name": "Suresh Patel",
            "customer_phone": "9876543210",
            "delivery_address": "Rewa, Madhya Pradesh",
            "fulfillment_type": "store_pickup",
            "items": [{"product_id": p_avail["id"], "quantity": 1}],
        })
        assert st == 201 and ord_res["order"]["status"] == "pending_acceptance"
        assert "wa.me/" in ord_res["whatsapp_notification"]["click_to_chat_url"]
        print(f"[PASS] 5. Order flow from recommended product succeeded ({ord_res['order']['order_code']})")
    finally:
        for pid in created_ids:
            req(f"/api/admin/products/{pid}", "DELETE", token=adm_token)

    print("\nALL AI SMART PRODUCT RECOMMENDATION & ORDER FLOW TESTS PASSED!")


if __name__ == "__main__":
    main()
