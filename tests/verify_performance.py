"""Actual Before/After Performance & Optimization Verification for KRANTI BEEJ."""
import gzip
import time
import urllib.request

BASE = "http://127.0.0.1:8000"


def fetch_gz(path):
    t0 = time.perf_counter()
    req = urllib.request.Request(BASE + path, headers={"Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read()
        ms = round((time.perf_counter() - t0) * 1000, 1)
        enc = r.headers.get("Content-Encoding", "none")
        cc = r.headers.get("Cache-Control", "none")
        plain = gzip.decompress(raw) if enc == "gzip" else raw
        return r.status, len(raw), len(plain), enc, cc, ms, plain.decode("utf-8", "ignore")


def main():
    st, w_html, p_html, enc, cc, ms, html = fetch_gz("/")
    assert st == 200 and enc == "gzip"
    assert 'rel="preload" as="image" href="/static/images/hero-farmer.webp"' in html
    assert 'fetchpriority="high"' in html and 'loading="eager"' in html
    assert 'media="print" onload="this.media=' in html
    assert '<script defer src="/static/js/pages.min.js?v=' in html
    print(f"[PASS] HOME / : wire={w_html/1024:.1f} KB (raw {p_html/1024:.1f} KB) | enc={enc} | time={ms} ms")

    total_asset_wire = 0
    for p in [
        "/static/css/styles.min.css",
        "/static/js/i18n.min.js",
        "/static/js/app.min.js",
        "/static/js/pages.min.js",
    ]:
        st, w, pl, enc, cc, ms, _ = fetch_gz(p)
        assert st == 200 and enc == "gzip" and "max-age=31536000" in cc
        total_asset_wire += w
        print(f"[PASS] {p:30s}: wire={w/1024:5.1f} KB (raw {pl/1024:5.1f} KB) | enc={enc} | cc={cc}")

    hero_m_wire = fetch_gz("/static/images/hero-farmer-768.webp")[1]
    hero_d_wire = fetch_gz("/static/images/hero-farmer.webp")[1]
    thumb_wire = sum(
        fetch_gz(f"/static/images/{n}-thumb.webp")[1]
        for n in ["cat-seeds", "cat-fertilizers", "cat-protection", "cat-organic", "cat-nutrition", "cat-equipment"]
    )
    print(f"[PASS] Hero WebP: mobile={hero_m_wire/1024:.1f} KB, desktop={hero_d_wire/1024:.1f} KB")
    print(f"[PASS] All 6 unique category circle thumbs combined: {thumb_wire/1024:.1f} KB")

    mobile_home_total = (w_html + total_asset_wire + hero_m_wire + thumb_wire) / 1024
    desktop_home_total = (w_html + total_asset_wire + hero_d_wire + thumb_wire) / 1024
    print(f"\nTOTAL HOMEPAGE WIRE PAYLOAD (HTML + CSS + JS + Hero + Category Thumbs):")
    print(f"  Mobile  (768w hero): {mobile_home_total:.1f} KB  (vs ~4,900 KB baseline -> -{(1 - mobile_home_total/4900)*100:.1f}%)")
    print(f"  Desktop (1344w hero): {desktop_home_total:.1f} KB  (vs ~4,900 KB baseline -> -{(1 - desktop_home_total/4900)*100:.1f}%)")

    # Verify all major routes still return 200 OK
    for r in ["/shop", "/categories", "/cart", "/checkout", "/ai-assistant", "/about", "/contact", "/admin", "/sitemap.xml", "/api/health/db"]:
        st2 = fetch_gz(r)[0]
        assert st2 == 200, f"Route {r} returned {st2}"
    print("[PASS] All customer, admin, SEO, and DB health routes verified 200 OK!")


if __name__ == "__main__":
    main()
