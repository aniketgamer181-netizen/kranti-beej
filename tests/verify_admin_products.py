"""End-to-End Verification for KRANTI BEEJ Admin Product Management System on MongoDB Atlas."""
import io
import json
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image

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
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def upload_test_image(token):
    buf = io.BytesIO()
    Image.new("RGB", (200, 200), (22, 56, 41)).save(buf, format="JPEG")
    img_bytes = buf.getvalue()
    boundary = "----KBUploadTest77"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="test_prod.jpg"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n"
    ).encode("utf-8") + img_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    r = urllib.request.Request(
        f"{BASE}/api/admin/upload-image?folder=products",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(r, timeout=15) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main():
    # 0. Confirm live MongoDB Atlas connection
    st, dbh = req("/api/health/db")
    assert st == 200 and dbh["db_mode"] == "mongodb" and dbh["mongodb_connected"] is True
    orders_before = dbh["collections"]["orders"]
    print(f"[PASS] 1. Connected to live MongoDB Atlas ({dbh['db_name']}), orders={orders_before}")

    # 1. Admin auth protection
    st, _ = req("/api/admin/products")
    assert st == 401
    st, adm = req("/api/auth/admin-login", "POST", {
        "email": "admin@krantibeej.in",
        "password": "KrantiAdmin@2027",
    })
    assert st == 200
    token = adm["access_token"]

    # 2. Backend input validation (discount_price >= price & invalid product_type rejected)
    st, _ = req("/api/admin/products", "POST", {
        "name_en": "Invalid Discount Test",
        "category_slug": "pesticides",
        "product_type": "Pesticide",
        "brand": "TestBrand",
        "price": 500,
        "discount_price": 550,
    }, token=token)
    assert st == 422, f"Expected 422 for invalid discount_price, got {st}"
    st, _ = req("/api/admin/products", "POST", {
        "name_en": "Invalid Type Test",
        "category_slug": "seeds",
        "product_type": "InvalidType",
        "brand": "TestBrand",
        "price": 500,
    }, token=token)
    assert st == 422, f"Expected 422 for invalid product_type, got {st}"
    print("[PASS] 2. Backend validation rejects invalid discount_price and product_type (422)")

    # 3. Upload product image safely
    st, up = upload_test_image(token)
    assert st == 200 and up["url"].startswith("/static/uploads/products/")
    uploaded_rel = up["url"].lstrip("/")
    uploaded_path = Path(r"d:\Kranti beej") / uploaded_rel
    assert uploaded_path.exists()
    print(f"[PASS] 3. Safe image upload stored at {up['url']}")

    pid = None
    try:
        # 4. Add Product to MongoDB Atlas
        st, created = req("/api/admin/products", "POST", {
            "name_en": "Atlas Test Crop Protectant",
            "name_hi": "एटलस परीक्षण फसल सुरक्षा",
            "category_slug": "fungicides",
            "product_type": "Pesticide",
            "brand": "Verified Atlas Brand",
            "price": 500,
            "discount_price": 450,
            "unit": "250 ml",
            "stock": 12,
            "min_stock_level": 5,
            "availability": "in_stock",
            "image": up["url"],
            "description_en": "Temporary verification product for Atlas CRUD test.",
            "suitable_crops": ["Paddy"],
            "crop_stages": ["vegetative"],
            "approved_label_problems": ["Leaf Blight"],
            "label_instructions": "Follow exact manufacturer label instructions printed on pack.",
            "safety_precautions": "Wear gloves and mask.",
            "is_active": True,
        }, token=token)
        assert st == 201 and created["discount_price"] == 450 and created["product_type"] == "Pesticide"
        pid = created["id"]
        slug = created["slug"]
        print(f"[PASS] 4. Added product to MongoDB Atlas (id={pid}, discount_price=450)")

        # 5. Admin Search & Filter
        st, filtered = req("/api/admin/products?search=Atlas+Test&product_type=Pesticide&active_status=active", token=token)
        assert st == 200 and any(x["id"] == pid for x in filtered)
        print("[PASS] 5. Admin search & filter (by text, product_type, active_status) OK")

        # 6. Edit Product
        st, edited = req(f"/api/admin/products/{pid}", "PUT", {"price": 520, "discount_price": 460}, token=token)
        assert st == 200 and edited["price"] == 520 and edited["discount_price"] == 460
        print("[PASS] 6. Edit product updated MongoDB Atlas record OK")

        # 7. Verify visibility on Customer Website & AI Recommendation (exact MongoDB price & stock)
        st, pub_prod = req(f"/api/products/{slug}")
        assert st == 200 and pub_prod["product"]["final_price"] == 460 and pub_prod["product"]["stock"] == 12
        st, pd_html = req(f"/product/{slug}")
        assert st == 200
        st, ai_rec = req("/api/ai/recommend", "POST", {
            "language": "en",
            "crop": "Paddy",
            "location": "District Rewa, Madhya Pradesh",
            "requirement": "disease_control",
            "crop_stage": "vegetative",
        })
        assert st == 200 and any(r["id"] == pid and r["final_price"] == 460 and r["stock"] == 12 for r in ai_rec["recommendations"])
        print("[PASS] 7. Customer website visibility & AI product matching verified from MongoDB Atlas")

        # 8. Quick Stock Update -> Low Stock & Out of Stock warnings + AI exclusion when 0
        st, low_res = req(f"/api/admin/products/{pid}/stock", "PATCH", {"stock": 3}, token=token)
        assert st == 200 and low_res["stock"] == 3 and low_res["availability"] == "limited"
        st, low_list = req("/api/admin/products?stock_status=low", token=token)
        assert any(x["id"] == pid and x["stock_alert"] == "low_stock" for x in low_list)

        st, oos_res = req(f"/api/admin/products/{pid}/stock", "PATCH", {"stock": 0}, token=token)
        assert st == 200 and oos_res["stock"] == 0 and oos_res["availability"] == "out_of_stock"
        st, ai_after_oos = req("/api/ai/recommend", "POST", {
            "language": "en", "crop": "Paddy", "requirement": "disease_control", "crop_stage": "vegetative",
        })
        assert all(r["id"] != pid for r in ai_after_oos["recommendations"]), "Out-of-stock item must not be recommended!"
        print("[PASS] 8. Quick stock update (low_stock & out_of_stock alerts + AI exclusion) OK")

        # 9. Active/Inactive toggle hides from customers
        st, _ = req(f"/api/admin/products/{pid}", "PUT", {"is_active": False}, token=token)
        assert st == 200
        st, _ = req(f"/api/products/{slug}")
        assert st == 404
        print("[PASS] 9. Inactive product hidden from customer storefront (404)")
    finally:
        # 10. Delete test product & test uploaded image
        if pid:
            st, _ = req(f"/api/admin/products/{pid}", "DELETE", token=token)
            assert st == 200
        if uploaded_path.exists():
            uploaded_path.unlink()

    st, dbh_after = req("/api/health/db")
    assert dbh_after["collections"]["orders"] == orders_before
    print("[PASS] 10. Test product & uploaded image cleaned up; existing orders untouched!")
    print("\nALL ADMIN PRODUCT MANAGEMENT & ATLAS TESTS PASSED!")


if __name__ == "__main__":
    main()
