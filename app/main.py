"""KRANTI BEEJ — FastAPI Main Application, Page Routes, and SEO Endpoints."""
import asyncio
import hashlib
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_escape
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, settings
from app.database import db_manager
from app.routers import admin, ai, auth, catalog, enquiries, orders, reviews, weather
from app.services.backup import backup_scheduler_loop
from app.services.qr_code import build_website_qr_url, generate_qr_svg


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db_manager.connect()
    scheduler_task = asyncio.create_task(backup_scheduler_loop())
    yield
    scheduler_task.cancel()
    await db_manager.close()


app = FastAPI(
    title="KRANTI BEEJ — Kranti E Fasal Krishi Seva Kendra",
    description="Premium Indian Agriculture E-Commerce Platform for District Rewa, Madhya Pradesh",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CachedStaticFiles(StaticFiles):
    """Serve static assets with long-term immutable browser caching."""
    async def get_response(self, path: str, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code == 200:
            lower = path.lower()
            if lower.endswith((".webp", ".jpg", ".jpeg", ".png", ".svg", ".css", ".js", ".woff2")):
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                resp.headers["Vary"] = "Accept-Encoding"
        return resp


def _compute_asset_version() -> str:
    h = hashlib.md5()
    for rel in [
        "static/css/styles.min.css",
        "static/js/i18n.min.js",
        "static/js/app.min.js",
        "static/js/pages.min.js",
    ]:
        p = BASE_DIR / rel
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:8] or "1"


ASSET_VERSION = _compute_asset_version()

# Mount static assets with long-term caching
app.mount("/static", CachedStaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# Include API routers
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(orders.router)
app.include_router(enquiries.router)
app.include_router(reviews.router)
app.include_router(weather.router)
app.include_router(ai.router)
app.include_router(admin.router)


_SHOP_CACHE: dict = {"ts": 0.0, "data": {}}


async def _get_cached_shop() -> dict:
    now = time.time()
    if _SHOP_CACHE["data"] and (now - _SHOP_CACHE["ts"]) < 60:
        return _SHOP_CACHE["data"]
    try:
        shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
        _SHOP_CACHE.update({"ts": now, "data": shop})
        return shop
    except Exception:
        return _SHOP_CACHE["data"] or {}


async def _base_ctx(request: Request, page_id: str, title: str, description: str):
    shop = await _get_cached_shop()
    return {
        "request": request,
        "page_id": page_id,
        "meta_title": title,
        "meta_description": description,
        "site_url": settings.SITE_URL.rstrip("/"),
        "google_site_verification": settings.GOOGLE_SITE_VERIFICATION,
        "asset_v": ASSET_VERSION,
        "shop": shop,
    }


@app.get("/api/health")
async def health():
    db_status = await db_manager.health_check()
    return {
        "status": db_status["status"],
        "brand": "KRANTI BEEJ",
        "db_mode": db_status["db_mode"],
        "mongodb_connected": db_status["mongodb_connected"],
        "db_name": db_status["db_name"],
    }


@app.get("/api/health/db")
async def health_db():
    return await db_manager.health_check()


@app.get("/api/website-qr.svg")
async def download_website_qr_svg(request: Request):
    qr_url = build_website_qr_url(str(request.base_url))
    svg = generate_qr_svg(qr_url, size=360)
    return Response(
        content=svg.encode("utf-8"),
        media_type="image/svg+xml",
        headers={"Content-Disposition": 'attachment; filename="KRANTI-BEEJ-Website-QR.svg"'},
    )


# ---------------------------------------------------------------------------
# SEO Endpoints: Google Search Console verification, robots.txt & sitemap.xml
# ---------------------------------------------------------------------------
@app.get("/googleb1bf2680b7ad73f6.html", response_class=HTMLResponse)
async def google_site_verification_file():
    return HTMLResponse(content="google-site-verification: googleb1bf2680b7ad73f6.html")


def _resolve_public_base_url(request: Request) -> str:
    """Resolve canonical production base URL (never localhost when served behind Render/reverse proxy)."""
    site = (settings.SITE_URL or "").strip().rstrip("/")
    if site and "127.0.0.1" not in site and "localhost" not in site:
        return site
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "https"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    if host:
        return f"{proto}://{host}".rstrip("/")
    return str(request.base_url).rstrip("/")


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt(request: Request):
    base = _resolve_public_base_url(request)
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /login\n"
        "Disallow: /account\n"
        "Disallow: /cart\n"
        "Disallow: /checkout\n"
        "Disallow: /api/\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )


@app.get("/sitemap.xml")
async def sitemap_xml(request: Request):
    base = _resolve_public_base_url(request)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    static_pages = [
        ("/", "daily", "1.0"),
        ("/shop", "daily", "0.9"),
        ("/categories", "weekly", "0.8"),
        ("/crop-solutions", "weekly", "0.8"),
        ("/ai-assistant", "weekly", "0.8"),
        ("/about", "monthly", "0.7"),
        ("/contact", "monthly", "0.7"),
        ("/track-order", "monthly", "0.5"),
        ("/privacy-policy", "yearly", "0.3"),
        ("/terms", "yearly", "0.3"),
        ("/return-refund-policy", "yearly", "0.3"),
    ]
    urls = []
    for path, freq, prio in static_pages:
        loc = xml_escape(f"{base}{path}")
        urls.append(
            f"  <url>\n"
            f"    <loc>{loc}</loc>\n"
            f"    <lastmod>{today}</lastmod>\n"
            f"    <changefreq>{freq}</changefreq>\n"
            f"    <priority>{prio}</priority>\n"
            f"  </url>"
        )

    products = await db_manager.db["products"].find(
        {"is_active": True, "is_demo": {"$ne": True}}
    ).to_list(500)
    for prod in products:
        slug = prod.get("slug") or prod["_id"]
        raw_dt = prod.get("updated_at") or prod.get("created_at") or ""
        lastmod = raw_dt[:10] if len(raw_dt) >= 10 else today
        loc = xml_escape(f"{base}/product/{slug}")
        urls.append(
            f"  <url>\n"
            f"    <loc>{loc}</loc>\n"
            f"    <lastmod>{lastmod}</lastmod>\n"
            f"    <changefreq>daily</changefreq>\n"
            f"    <priority>0.8</priority>\n"
            f"  </url>"
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )
    return Response(
        content=xml.encode("utf-8"),
        media_type="application/xml; charset=utf-8",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=3600",
        },
    )


# ---------------------------------------------------------------------------
# Website Pages (All 16 Customer Pages + Separate Admin Dashboard)
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def page_home(request: Request):
    ctx = await _base_ctx(
        request,
        "home",
        "KRANTI BEEJ (क्रान्ति बीज) | Kranti E Fasal Krishi Seva Kendra, Rewa",
        "Trusted agriculture store in Rewa, Madhya Pradesh for seeds, paddy, wheat, fertilizers, crop protection, organic inputs, agricultural equipment, and AI farming guidance.",
    )
    return templates.TemplateResponse(request=request, name="index.html", context=ctx)


@app.get("/shop", response_class=HTMLResponse)
async def page_shop(request: Request):
    ctx = await _base_ctx(
        request,
        "shop",
        "Shop All Agriculture Products | KRANTI BEEJ Rewa",
        "Browse seeds, paddy seeds, wheat seeds, fertilizers, pesticides, fungicides, herbicides, organic products, crop nutrition, and agricultural equipment at KRANTI BEEJ.",
    )
    return templates.TemplateResponse(request=request, name="shop.html", context=ctx)


@app.get("/product/{slug}", response_class=HTMLResponse)
async def page_product_detail(request: Request, slug: str):
    prod = await db_manager.db["products"].find_one({"$or": [{"slug": slug}, {"_id": slug}]})
    title = f"{prod['name_en']} | KRANTI BEEJ" if prod else "Product Details | KRANTI BEEJ"
    desc = (prod.get("description_en", "")[:155] if prod else "View agricultural product specifications and order request options at KRANTI BEEJ.")
    ctx = await _base_ctx(request, "product", title, desc)
    ctx["product_slug"] = slug
    return templates.TemplateResponse(request=request, name="product_detail.html", context=ctx)


@app.get("/categories", response_class=HTMLResponse)
async def page_categories(request: Request):
    ctx = await _base_ctx(
        request,
        "categories",
        "Product Categories | KRANTI BEEJ (क्रान्ति बीज)",
        "Explore all 10 agricultural product categories including Seeds, Paddy, Wheat, Fertilizers, Crop Protection, Organic Products, Crop Nutrition, and Farm Equipment.",
    )
    return templates.TemplateResponse(request=request, name="categories.html", context=ctx)


@app.get("/cart", response_class=HTMLResponse)
async def page_cart(request: Request):
    ctx = await _base_ctx(
        request,
        "cart",
        "Shopping Cart | KRANTI BEEJ",
        "Review your selected agricultural products and proceed to checkout or send a WhatsApp order request.",
    )
    return templates.TemplateResponse(request=request, name="cart.html", context=ctx)


@app.get("/checkout", response_class=HTMLResponse)
async def page_checkout(request: Request):
    ctx = await _base_ctx(
        request,
        "checkout",
        "Checkout & Order Request | KRANTI BEEJ",
        "Submit your agricultural order request to Kranti E Fasal Krishi Seva Kendra, Rewa for shopkeeper confirmation.",
    )
    return templates.TemplateResponse(request=request, name="checkout.html", context=ctx)


@app.get("/track-order", response_class=HTMLResponse)
async def page_track_order(request: Request):
    ctx = await _base_ctx(
        request,
        "track",
        "Track Your Order | KRANTI BEEJ",
        "Check live approval and fulfillment status of your KRANTI BEEJ order request.",
    )
    return templates.TemplateResponse(request=request, name="track_order.html", context=ctx)


@app.get("/account", response_class=HTMLResponse)
async def page_account(request: Request):
    ctx = await _base_ctx(
        request,
        "account",
        "My Account | KRANTI BEEJ",
        "Manage your farmer profile, saved wishlist, and order request history at KRANTI BEEJ.",
    )
    return templates.TemplateResponse(request=request, name="account.html", context=ctx)


@app.get("/login", response_class=HTMLResponse)
async def page_login(request: Request):
    ctx = await _base_ctx(
        request,
        "login",
        "Login & Register | KRANTI BEEJ",
        "Sign in or create a farmer account at KRANTI BEEJ to track orders and save wishlist products.",
    )
    return templates.TemplateResponse(request=request, name="login.html", context=ctx)


@app.get("/crop-solutions", response_class=HTMLResponse)
async def page_crop_solutions(request: Request):
    ctx = await _base_ctx(
        request,
        "crop_solutions",
        "Crop Solutions & Seasonal Guides | KRANTI BEEJ Rewa",
        "Practical Kharif and Rabi crop guidance for Rewa and Madhya Pradesh farmers covering paddy, wheat, pulses, mustard, and vegetables.",
    )
    return templates.TemplateResponse(request=request, name="crop_solutions.html", context=ctx)


@app.get("/ai-assistant", response_class=HTMLResponse)
async def page_ai_assistant(request: Request):
    ctx = await _base_ctx(
        request,
        "ai",
        "AI Agriculture Assistant (एआई कृषि सहायक) | KRANTI BEEJ",
        "Ask farming questions in Hindi or English and upload crop photos for safe preliminary agricultural guidance.",
    )
    return templates.TemplateResponse(request=request, name="ai_assistant.html", context=ctx)


@app.get("/about", response_class=HTMLResponse)
async def page_about(request: Request):
    ctx = await _base_ctx(
        request,
        "about",
        "About Us | KRANTI BEEJ — Kranti E Fasal Krishi Seva Kendra",
        "Learn about KRANTI BEEJ (Kranti E Fasal Krishi Seva Kendra), Proprietor Sachin Singh, serving farmers across District Rewa, Madhya Pradesh.",
    )
    return templates.TemplateResponse(request=request, name="about.html", context=ctx)


@app.get("/contact", response_class=HTMLResponse)
async def page_contact(request: Request):
    ctx = await _base_ctx(
        request,
        "contact",
        "Contact Us | KRANTI BEEJ Rewa (9009397520)",
        "Visit Kranti E Fasal Krishi Seva Kendra on Beeda Semaria Road, next to J.J. Convent School, District Rewa, Madhya Pradesh, or call 9009397520.",
    )
    website_qr_url = build_website_qr_url(str(request.base_url))
    ctx["website_qr_url"] = website_qr_url
    ctx["website_qr_svg"] = generate_qr_svg(website_qr_url, size=220)
    return templates.TemplateResponse(request=request, name="contact.html", context=ctx)


@app.get("/privacy-policy", response_class=HTMLResponse)
async def page_privacy(request: Request):
    ctx = await _base_ctx(
        request,
        "policy",
        "Privacy Policy | KRANTI BEEJ",
        "How KRANTI BEEJ collects, protects, and uses customer information.",
    )
    ctx["policy_type"] = "privacy"
    return templates.TemplateResponse(request=request, name="policy.html", context=ctx)


@app.get("/terms", response_class=HTMLResponse)
async def page_terms(request: Request):
    ctx = await _base_ctx(
        request,
        "policy",
        "Terms & Conditions | KRANTI BEEJ",
        "Terms and conditions for browsing products and submitting order requests on KRANTI BEEJ.",
    )
    ctx["policy_type"] = "terms"
    return templates.TemplateResponse(request=request, name="policy.html", context=ctx)


@app.get("/return-refund-policy", response_class=HTMLResponse)
async def page_returns(request: Request):
    ctx = await _base_ctx(
        request,
        "policy",
        "Return & Refund Policy | KRANTI BEEJ",
        "Transparent return, replacement, and cancellation policy for agricultural supplies at KRANTI BEEJ.",
    )
    ctx["policy_type"] = "returns"
    return templates.TemplateResponse(request=request, name="policy.html", context=ctx)


@app.get("/admin", response_class=HTMLResponse)
async def page_admin(request: Request):
    ctx = await _base_ctx(
        request,
        "admin",
        "Admin Dashboard | KRANTI BEEJ",
        "Secure shopkeeper management dashboard for KRANTI BEEJ.",
    )
    return templates.TemplateResponse(request=request, name="admin.html", context=ctx)
