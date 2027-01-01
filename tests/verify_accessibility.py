"""WCAG 2.1 AA Accessibility Audit & Verification Script for KRANTI BEEJ."""
import pathlib
import re

TEMPLATES_DIR = pathlib.Path(r"d:\Kranti beej\templates")


def rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = [int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
    def lin(c): return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(c1: str, c2: str) -> float:
    l1, l2 = rel_luminance(c1), rel_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def audit_templates():
    issues = []
    for f in sorted(TEMPLATES_DIR.glob("*.html")):
        t = f.read_text(encoding="utf-8")
        hs = [int(x) for x in re.findall(r"<h([1-6])\b", t)]
        # Check heading skips (e.g. h1 -> h3 or h2 -> h4)
        skips = []
        for i in range(1, len(hs)):
            if hs[i] > hs[i - 1] + 1:
                skips.append(f"h{hs[i-1]}->h{hs[i]}")

        labels = set(re.findall(r'for="([^"]+)"', t))
        unlabelled = []
        for m in re.finditer(r'<(?:input|select|textarea)\b[^>]*id="([^"]+)"[^>]*>', t):
            tag = m.group(0)
            iid = m.group(1)
            if iid not in labels and "aria-label=" not in tag:
                unlabelled.append(iid)

        imgs_no_alt = re.findall(r"<img(?![^>]*\balt=)[^>]*>", t)
        print(f"{f.name:22s} headings={hs} | skips={skips} | unlabelled={unlabelled} | imgs_no_alt={len(imgs_no_alt)}")
        if skips:
            issues.append(f"{f.name}: heading skips {skips}")
        if unlabelled:
            issues.append(f"{f.name}: unlabelled inputs {unlabelled}")
        if imgs_no_alt:
            issues.append(f"{f.name}: {len(imgs_no_alt)} images without alt")
    return issues


if __name__ == "__main__":
    issues = audit_templates()
    print("\nISSUES FOUND:", len(issues))
    for i in issues:
        print(" -", i)
