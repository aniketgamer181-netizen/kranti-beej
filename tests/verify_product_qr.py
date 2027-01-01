"""End-to-End Verification for KRANTI BEEJ Unique Product QR Codes."""
import json
import urllib.request

BASE = "http://127.0.0.1:8000"


def req(path, method="GET", body=None, token=None, raw=False):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(
        BASE + path,
        data=(json.dumps(body).encode("utf-8") if body is not None else None),
        headers=headers,
        method=method,
    )
    with urllib.request.urlopen(r, timeout=15) as resp:
        data = resp.read()
        if raw:
            return resp.status, data
        ctype = resp.headers.get("Content-Type", "")
        text = data.decode("utf-8")
        return resp.status, (json.loads(text) if "json" in ctype else text)


def main():
    st, adm = req("/api/auth/admin-login", "POST", {
        "email": "admin@krantibeej.in",
        "password": "KrantiAdmin@2027",
    })
    assert st == 200
    tok = adm["access_token"]

    st, prod = req("/api/admin/products", "POST", {
        "name_en": "QR Test Paddy Seed",
        "category_slug": "paddy-seeds",
        "product_type": "Seed",
        "brand": "VerifiedQR",
        "price": 800,
        "stock": 10,
        "availability": "in_stock",
    }, token=tok)
    assert st == 201
    pid = prod["id"]

    try:
        st, qr = req(f"/api/admin/products/{pid}/qr", token=tok)
        assert st == 200 and qr["qr_url"].endswith(f"/product/{pid}") and "<svg" in qr["svg"]
        st, svg_b = req(f"/api/admin/products/{pid}/qr.svg", token=tok, raw=True)
        assert st == 200 and b"<svg" in svg_b
        st, pdf_b = req(f"/api/admin/products/{pid}/qr.pdf", token=tok, raw=True)
        assert st == 200 and pdf_b.startswith(b"%PDF-")
        print(f"[PASS] 1. Unique QR generated (url={qr['qr_url']}, svg={len(svg_b)}B, pdf={len(pdf_b)}B)")

        # Scan simulation BEFORE edit -> opens exact product page
        st, html1 = req(f"/product/{pid}")
        assert st == 200 and f'data-slug="{pid}"' in html1
        st, api1 = req(f"/api/products/{pid}")
        assert st == 200 and api1["product"]["name_en"] == "QR Test Paddy Seed"

        # Edit product name & price -> QR URL stays identical & still opens updated product
        st, _ = req(f"/api/admin/products/{pid}", "PUT", {
            "name_en": "QR Test Paddy Seed UPDATED",
            "price": 850,
        }, token=tok)
        assert st == 200
        st, qr2 = req(f"/api/admin/products/{pid}/qr", token=tok)
        assert qr2["qr_url"] == qr["qr_url"], "QR URL must remain permanent after product edit!"
        st, api2 = req(f"/api/products/{pid}")
        assert st == 200 and api2["product"]["name_en"] == "QR Test Paddy Seed UPDATED" and api2["product"]["price"] == 850
        print("[PASS] 2. Scanning QR opens exact product detail page and stays permanently linked after edits")
    finally:
        req(f"/api/admin/products/{pid}", "DELETE", token=tok)

    print("[PASS] 3. Test product cleaned up. ALL PRODUCT QR CODE TESTS PASSED!")


if __name__ == "__main__":
    main()
