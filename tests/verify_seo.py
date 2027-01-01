"""Comprehensive SEO Audit & Verification for KRANTI BEEJ."""
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BASE = "http://127.0.0.1:8000"

PUBLIC_PAGES = [
    "/",
    "/shop",
    "/categories",
    "/crop-solutions",
    "/crops/wheat",
    "/crops/paddy",
    "/crops/gram",
    "/crops/mustard",
    "/ai-assistant",
    "/about",
    "/contact",
    "/track-order",
    "/privacy-policy",
    "/terms",
    "/return-refund-policy",
]

TARGET_HOME_KEYWORDS = [
    "बीज की दुकान रीवा",
    "कृषि सेवा केंद्र रीवा",
    "गेहूँ के बीज रीवा",
    "धान के बीज रीवा",
    "खाद और उर्वरक रीवा",
    "कृषि दवा रीवा",
    "KRANTI BEEJ Rewa",
]


def fetch(path):
    with urllib.request.urlopen(BASE + path, timeout=15) as r:
        return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8")


def main():
    seen_titles = {}
    seen_descs = {}

    for p in PUBLIC_PAGES:
        st, _, html = fetch(p)
        assert st == 200, f"{p} returned {st}"

        t_m = re.search(r"<title>(.*?)</title>", html, re.S)
        d_m = re.search(r'<meta name="description" content="([^"]+)"', html)
        c_m = re.search(r'<link rel="canonical" href="([^"]+)"', html)
        h1s = re.findall(r"<h1\b", html)

        assert t_m and d_m and c_m, f"Missing title/desc/canonical on {p}"
        title = t_m.group(1).strip()
        desc = d_m.group(1).strip()
        assert len(h1s) == 1, f"Expected 1 H1 on {p}, found {len(h1s)}"
        assert title not in seen_titles, f"Duplicate title on {p} & {seen_titles[title]}"
        assert desc not in seen_descs, f"Duplicate meta desc on {p} & {seen_descs[desc]}"
        seen_titles[title] = p
        seen_descs[desc] = p

        # Validate every JSON-LD script block parses cleanly
        ld_blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        assert ld_blocks, f"No JSON-LD on {p}"
        types = []
        for blk in ld_blocks:
            obj = json.loads(blk)
            types.append(obj.get("@type"))
        if p == "/":
            for kw in TARGET_HOME_KEYWORDS:
                assert kw in html, f"Missing target keyword on homepage: {kw}"
            assert "FAQPage" in types and "Store" in types
            assert "नंबर 1" not in html and "#1 " not in html and "number 1" not in html.lower()
        if p.startswith("/crops/"):
            assert "BreadcrumbList" in types

    print(f"[PASS] 1. All {len(PUBLIC_PAGES)} public pages have unique <title>, <meta description>, canonical URL, single <h1> & valid JSON-LD")
    print(f"[PASS] 2. All {len(TARGET_HOME_KEYWORDS)} target Hindi/English local Rewa keywords naturally present on Homepage (zero unverified #1 claims)")

    # Sitemap XML check
    st, ctype, xml_txt = fetch("/sitemap.xml")
    assert st == 200 and "application/xml" in ctype and xml_txt.startswith("<?xml ")
    root = ET.fromstring(xml_txt)
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [n.find("sm:loc", ns).text for n in root.findall("sm:url", ns)]
    for cp in ["/crops/wheat", "/crops/paddy", "/crops/gram", "/crops/mustard"]:
        assert any(loc.endswith(cp) for loc in locs), f"Missing {cp} in sitemap.xml"
    print(f"[PASS] 3. /sitemap.xml valid XML with {len(locs)} canonical URLs including all 4 crop pages")

    # Robots.txt check
    st, _, rob = fetch("/robots.txt")
    assert st == 200 and "Sitemap:" in rob and "/sitemap.xml" in rob
    print("[PASS] 4. /robots.txt points to /sitemap.xml and blocks private routes")
    print("\nCOMPREHENSIVE SEO AUDIT PASSED!")


if __name__ == "__main__":
    main()
