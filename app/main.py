"""KRANTI BEEJ — FastAPI Main Application, Page Routes, and SEO Endpoints."""
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static assets
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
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


async def _base_ctx(request: Request, page_id: str, title: str, description: str):
    shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
    return {
        "request": request,
        "page_id": page_id,
        "meta_title": title,
        "meta_description": description,
        "site_url": settings.SITE_URL.rstrip("/"),
        "google_site_verification": settings.GOOGLE_SITE_VERIFICATION,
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
@app.get("/google280851e0241de873.html", response_class=HTMLResponse)
async def google_site_verification_file():
    return HTMLResponse(content="google-site-verification: google280851e0241de873.html")


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt():
    base = settings.SITE_URL.rstrip("/")
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /api/admin/\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )


@app.get("/sitemap.xml")
async def sitemap_xml():
    base = settings.SITE_URL.rstrip("/")
    static_paths = [
        "/",
        "/shop",
        "/categories",
        "/crop-solutions",
        "/ai-assistant",
        "/about",
        "/contact",
        "/track-order",
        "/privacy-policy",
        "/terms",
        "/return-refund-policy",
    ]
    products = await db_manager.db["products"].find({"is_active": True}).to_list(500)
    urls = [f"<url><loc>{base}{p}</loc><changefreq>weekly</changefreq></url>" for p in static_paths]
    for prod in products:
        slug = prod.get("slug", prod["_id"])
        urls.append(f"<url><loc>{base}/product/{slug}</loc><changefreq>daily</changefreq></url>")
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>"
    )
    return Response(content=xml, media_type="application/xml")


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
