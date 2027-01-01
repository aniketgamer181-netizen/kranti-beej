"""Build script for KRANTI BEEJ Web Performance Optimization:
1. Converts large static JPG images to responsive WebP sizes (without noticeable quality loss).
2. Generates minified production CSS and JS files (preserving source files intact).
"""
import re
from pathlib import Path
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent.parent
IMG_DIR = BASE_DIR / "static" / "images"
CSS_DIR = BASE_DIR / "static" / "css"
JS_DIR = BASE_DIR / "static" / "js"


def optimize_images():
    print("=== Optimizing Images to Responsive WebP ===")
    before_total = 0
    after_total = 0

    for jpg in sorted(IMG_DIR.glob("*.jpg")):
        before_total += jpg.stat().st_size
        stem = jpg.stem
        with Image.open(jpg) as im:
            im = im.convert("RGB")
            if stem == "hero-farmer":
                # Desktop hero (1344w), Tablet (768w), Mobile (480w)
                for width, suffix, qual in [(1344, "", 74), (768, "-768", 74), (480, "-480", 74)]:
                    copy_im = im.copy()
                    copy_im.thumbnail((width, width), Image.Resampling.LANCZOS)
                    out = IMG_DIR / f"{stem}{suffix}.webp"
                    copy_im.save(out, format="WEBP", quality=qual, method=6)
                    if suffix == "":
                        after_total += out.stat().st_size
                    print(f"  {jpg.name} -> {out.name} ({copy_im.size[0]}x{copy_im.size[1]}, {out.stat().st_size/1024:.1f} KB)")
            elif stem == "about-store":
                for width, suffix, qual in [(1200, "", 75), (640, "-640", 75)]:
                    copy_im = im.copy()
                    copy_im.thumbnail((width, width), Image.Resampling.LANCZOS)
                    out = IMG_DIR / f"{stem}{suffix}.webp"
                    copy_im.save(out, format="WEBP", quality=qual, method=6)
                    if suffix == "":
                        after_total += out.stat().st_size
                    print(f"  {jpg.name} -> {out.name} ({copy_im.size[0]}x{copy_im.size[1]}, {out.stat().st_size/1024:.1f} KB)")
            elif stem == "kranti-beej-shop":
                # Original real shop photograph: preserve full resolution & sharpness without cropping
                for max_w, suffix, qual in [(None, "", 85), (360, "-360", 82)]:
                    copy_im = im.copy()
                    if max_w and copy_im.size[0] > max_w:
                        new_h = round(copy_im.size[1] * (max_w / copy_im.size[0]))
                        copy_im = copy_im.resize((max_w, new_h), Image.Resampling.LANCZOS)
                    out = IMG_DIR / f"{stem}{suffix}.webp"
                    copy_im.save(out, format="WEBP", quality=qual, method=6)
                    if suffix == "":
                        after_total += out.stat().st_size
                    print(f"  {jpg.name} -> {out.name} ({copy_im.size[0]}x{copy_im.size[1]}, {out.stat().st_size/1024:.1f} KB)")
            else:
                # Category & product card images: 600x600 WebP + 160x160 circle thumb WebP
                for width, suffix, qual in [(600, "", 75), (160, "-thumb", 72)]:
                    copy_im = im.copy()
                    copy_im.thumbnail((width, width), Image.Resampling.LANCZOS)
                    out = IMG_DIR / f"{stem}{suffix}.webp"
                    copy_im.save(out, format="WEBP", quality=qual, method=6)
                    if suffix == "":
                        after_total += out.stat().st_size
                    print(f"  {jpg.name} -> {out.name} ({copy_im.size[0]}x{copy_im.size[1]}, {out.stat().st_size/1024:.1f} KB)")

    pct = (1 - after_total / before_total) * 100 if before_total else 0
    print(f"PRIMARY IMAGES: {before_total/1024:.1f} KB -> {after_total/1024:.1f} KB (-{pct:.1f}%)\n")


def minify_css(text: str) -> str:
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*([{}:;,>+~])\s*", r"\1", text)
    text = text.replace(";}", "}")
    return text.strip()


def minify_js_safe(text: str) -> str:
    """Safe line-oriented JS minifier that strips comments/blank lines without breaking strings or regexes."""
    lines = []
    in_block = False
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if in_block:
            if "*/" in s:
                in_block = False
            continue
        if s.startswith("/*"):
            if "*/" not in s:
                in_block = True
            continue
        if s.startswith("//"):
            continue
        lines.append(s)
    return "\n".join(lines)


def optimize_assets():
    print("=== Minifying CSS & JS ===")
    for css_file in sorted(CSS_DIR.glob("*.css")):
        if css_file.name.endswith(".min.css"):
            continue
        src = css_file.read_text(encoding="utf-8")
        out = css_file.with_name(css_file.stem + ".min.css")
        minified = minify_css(src)
        out.write_text(minified, encoding="utf-8")
        print(f"  {css_file.name:16s} {len(src)/1024:6.1f} KB -> {out.name:18s} {len(minified)/1024:6.1f} KB")

    for js_file in sorted(JS_DIR.glob("*.js")):
        if js_file.name.endswith(".min.js"):
            continue
        src = js_file.read_text(encoding="utf-8")
        out = js_file.with_name(js_file.stem + ".min.js")
        minified = minify_js_safe(src)
        out.write_text(minified, encoding="utf-8")
        print(f"  {js_file.name:16s} {len(src)/1024:6.1f} KB -> {out.name:18s} {len(minified)/1024:6.1f} KB")


if __name__ == "__main__":
    optimize_images()
    optimize_assets()
