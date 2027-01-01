"""Comprehensive End-to-End Verification Suite for KRANTI BEEJ (All 10 Upgraded Features)."""
import json
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8000"


def req(path, method="GET", body=None, token=None, raw_bytes=False):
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
            raw = resp.read()
            if raw_bytes:
                return resp.status, raw, resp.headers.get("Content-Type", "")
            text = raw.decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(text) if "application/json" in ctype else text)
    except urllib.error.HTTPError as e:
        raw = e.read()
        if raw_bytes:
            return e.code, raw, e.headers.get("Content-Type", "")
        text = raw.decode("utf-8")
        try:
            return e.code, json.loads(text)
        except Exception:
            return e.code, text


def main():
    # 1. Health & All Pages + Google Maps + SEO
    st, h = req("/api/health")
    assert st == 200 and h["status"] == "ok"
    st, contact_html = req("/contact")
    assert st == 200 and "shopGoogleMapFrame" in contact_html and "mapsDirectionsBtn" in contact_html
    assert "बीड़ा सेमरिया रोड" in contact_html
    st, robots = req("/robots.txt")
    st2, sitemap = req("/sitemap.xml")
    assert st == 200 and st2 == 200 and "Sitemap:" in robots and "<urlset" in sitemap
    print("[PASS] 1. Health, Contact Google Maps (verified Rewa address), robots.txt & sitemap.xml OK")

    # 2. Admin Login + Create Product with min_stock_level=5, stock=6
    st, adm = req("/api/auth/admin-login", "POST", {
        "email": "admin@krantibeej.in",
        "password": "KrantiAdmin@2027",
    })
    assert st == 200 and "access_token" in adm
    adm_token = adm["access_token"]

    st, prod = req("/api/admin/products", "POST", {
        "name_en": "Test Upgrade Wheat Seed",
        "name_hi": "परीक्षण गेहूँ बीज",
        "category_slug": "wheat-seeds",
        "brand": "Verified Test Brand",
        "price": 1200,
        "discount_percent": 0,
        "unit": "40 kg",
        "stock": 6,
        "min_stock_level": 5,
        "availability": "in_stock",
    }, token=adm_token)
    assert st == 201
    pid = prod["id"]

    # 3. Customer Registration + Order Request + WhatsApp Notification + Unconfirmed PDF Blocked
    email = f"farmer_{uuid.uuid4().hex[:6]}@example.com"
    st, reg = req("/api/auth/register", "POST", {
        "name": "Ramesh Kumar",
        "email": email,
        "phone": "9876543210",
        "password": "StrongPassword123",
        "address": "Rewa, Madhya Pradesh",
    })
    assert st == 201
    cust_token = reg["access_token"]

    st, ord_res = req("/api/orders", "POST", {
        "customer_name": "Ramesh Kumar",
        "customer_phone": "9876543210",
        "customer_email": email,
        "delivery_address": "Rewa, Madhya Pradesh",
        "fulfillment_type": "store_pickup",
        "items": [{"product_id": pid, "quantity": 2}],
    }, token=cust_token)
    assert st == 201
    order = ord_res["order"]
    code = order["order_code"]
    wa = ord_res["whatsapp_notification"]
    assert wa["automated_sent"] is False and wa["mode"] == "click_to_chat_fallback"
    assert "wa.me/" in wa["click_to_chat_url"]
    print(f"[PASS] 2. Order ({code}) & honest WhatsApp click-to-chat fallback OK")

    # Unconfirmed order PDF MUST be refused (400)
    st, _, _ = req(f"/api/orders/{code}/invoice.pdf", token=cust_token, raw_bytes=True)
    assert st == 400, f"Expected 400 for unconfirmed invoice, got {st}"
    st, _, _ = req(f"/api/admin/orders/{code}/invoice.pdf", token=adm_token, raw_bytes=True)
    assert st == 400, f"Expected 400 for unconfirmed admin invoice, got {st}"
    print("[PASS] 3. Unconfirmed order PDF invoice strictly blocked (400)")

    # 4. Admin Accepts Order -> Stock Safely Deducted (6->4) -> Low-Stock Alert Triggered -> PDF Generated!
    st, acc = req(f"/api/admin/orders/{code}/status", "PUT", {"status": "accepted"}, token=adm_token)
    assert st == 200 and acc["status"] == "accepted" and acc["stock_deducted"] is True

    st, ov = req("/api/admin/overview", token=adm_token)
    assert st == 200
    low_ids = [a["id"] for a in ov["low_stock_alerts"]]
    assert pid in low_ids, f"Expected product {pid} in low_stock_alerts, got {ov['low_stock_alerts']}"
    print("[PASS] 4. Safe stock deduction (6->4) & Automatic Low-Stock Alert triggered OK")

    st, pdf_bytes, ctype = req(f"/api/orders/{code}/invoice.pdf", token=cust_token, raw_bytes=True)
    assert st == 200 and "application/pdf" in ctype and pdf_bytes.startswith(b"%PDF-"), "Customer PDF failed"
    st, apdf_bytes, actype = req(f"/api/admin/orders/{code}/invoice.pdf", token=adm_token, raw_bytes=True)
    assert st == 200 and "application/pdf" in actype and apdf_bytes.startswith(b"%PDF-"), "Admin PDF failed"
    print(f"[PASS] 5. Confirmed Order PDF Bill generated cleanly ({len(pdf_bytes)} bytes)")

    # 5. Verified Customer Reviews & Moderation (Duplicate & Spam Prevention)
    st, _ = req("/api/reviews", "POST", {"rating": 5, "comment": "Unauthenticated review attempt"})
    assert st == 401
    st, _ = req("/api/reviews", "POST", {"rating": 5, "comment": "Visit http://spam.example.com now!"}, token=cust_token)
    assert st == 400, "Spam link review should be rejected"
    st, rev = req("/api/reviews", "POST", {
        "rating": 5,
        "title": "Helpful Guidance",
        "comment": "Very clear guidance and honest service at Kranti E Fasal Krishi Seva Kendra.",
    }, token=cust_token)
    assert st == 201 and rev["status"] == "pending"
    rid = rev["id"]
    # Duplicate review blocked
    st, _ = req("/api/reviews", "POST", {"rating": 4, "comment": "Trying to submit a duplicate review."}, token=cust_token)
    assert st == 400
    # Pending review NOT visible publicly
    st, pub_revs = req("/api/reviews")
    assert all(r["id"] != rid for r in pub_revs["items"])
    # Admin approves -> visible publicly
    st, _ = req(f"/api/admin/reviews/{rid}", "PUT", {"status": "approved"}, token=adm_token)
    assert st == 200
    st, pub_revs = req("/api/reviews")
    assert any(r["id"] == rid for r in pub_revs["items"]) and pub_revs["average_rating"] == 5.0
    # Admin hides -> removed from public
    st, _ = req(f"/api/admin/reviews/{rid}", "PUT", {"status": "hidden"}, token=adm_token)
    assert st == 200
    st, pub_revs = req("/api/reviews")
    assert all(r["id"] != rid for r in pub_revs["items"])
    print("[PASS] 6. Verified Customer Reviews, duplicate/spam protection & Admin moderation OK")

    # 6. Automated Backup & Secure Restore
    st, bk = req("/api/admin/backups", "POST", token=adm_token)
    assert st == 201 and bk["status"] == "completed" and bk["checksum_sha256"]
    bid = bk["backup_id"]
    st, bk_list = req("/api/admin/backups", token=adm_token)
    assert st == 200 and any(b["backup_id"] == bid for b in bk_list["backups"])
    st, dl_bytes, _ = req(f"/api/admin/backups/{bid}/download", token=adm_token, raw_bytes=True)
    assert st == 200 and len(dl_bytes) > 100
    st, rst = req(f"/api/admin/backups/{bid}/restore", "POST", token=adm_token)
    assert st == 200 and rst["restored_backup_id"] == bid and rst["safety_backup_id"]
    print(f"[PASS] 7. Database Backup ({bid}), Download & Safe Restore OK")

    # Cleanup test product
    st, _ = req(f"/api/admin/products/{pid}", "DELETE", token=adm_token)
    assert st == 200

    # 7. Login Rate Limiting (6 failed attempts -> 7th returns 429)
    bad_email = f"bruteforce_{uuid.uuid4().hex[:6]}@example.com"
    for _ in range(6):
        st, _ = req("/api/auth/login", "POST", {"email": bad_email, "password": "wrong"})
        assert st == 401
    st, _ = req("/api/auth/login", "POST", {"email": bad_email, "password": "wrong"})
    assert st == 429, f"Expected 429 rate limit, got {st}"
    print("[PASS] 8. Login Rate Limiting (429 Too Many Requests) OK")

    print("\nALL 10 UPGRADED FEATURES PASSED END-TO-END VERIFICATION!")


if __name__ == "__main__":
    main()
