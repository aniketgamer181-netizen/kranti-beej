"""KRANTI BEEJ — FastAPI Main Application, Page Routes, and SEO Endpoints."""
import asyncio
import hashlib
import json
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_escape
from fastapi import FastAPI, HTTPException, Request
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
        "Disallow: /reset-password\n"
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
        ("/crops/wheat", "weekly", "0.8"),
        ("/crops/paddy", "weekly", "0.8"),
        ("/crops/gram", "weekly", "0.8"),
        ("/crops/mustard", "weekly", "0.8"),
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
        "KRANTI BEEJ – Kranti E Fasal Krishi Seva Kendra in Rewa, Madhya Pradesh",
        "KRANTI BEEJ (क्रान्ति बीज) – Kranti E Fasal Krishi Seva Kendra, Beeda Semaria Road, Next to J.J. Convent School, District Rewa, Madhya Pradesh. बीज की दुकान रीवा, गेहूँ व धान के बीज, खाद और उर्वरक, कृषि दवा और एआई कृषि सहायता। कॉल: 9009397520।",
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
    prod = await db_manager.db["products"].find_one(
        {"$or": [{"slug": slug}, {"_id": slug}], "is_active": True, "is_demo": {"$ne": True}}
    )
    title = f"{prod['name_en']} | KRANTI BEEJ Rewa" if prod else "Product Details | KRANTI BEEJ Rewa"
    desc = (
        prod.get("description_en", "")[:155]
        if prod and prod.get("description_en")
        else "View verified agricultural product specifications, availability, and WhatsApp order options at KRANTI BEEJ, District Rewa, Madhya Pradesh."
    )
    ctx = await _base_ctx(request, "product", title, desc)
    ctx["product_slug"] = slug
    if prod:
        base = _resolve_public_base_url(request)
        price = float(prod.get("price", 0))
        dprice = prod.get("discount_price")
        final_p = float(dprice) if (dprice is not None and float(dprice) > 0 and float(dprice) < price) else price
        avail_map = {
            "in_stock": "https://schema.org/InStock",
            "limited": "https://schema.org/LimitedAvailability",
            "out_of_stock": "https://schema.org/OutOfStock",
        }
        schema_obj = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": prod.get("name_en", ""),
            "brand": {"@type": "Brand", "name": prod.get("brand", "KRANTI BEEJ")},
            "description": prod.get("description_en", ""),
            "image": f"{base}{prod.get('image', '/static/images/cat-seeds.webp')}",
            "offers": {
                "@type": "Offer",
                "priceCurrency": "INR",
                "price": round(final_p, 2),
                "availability": avail_map.get(prod.get("availability", ""), "https://schema.org/InStock"),
                "url": f"{base}/product/{prod.get('slug', prod['_id'])}",
                "seller": {"@type": "Organization", "name": "KRANTI BEEJ - Kranti E Fasal Krishi Seva Kendra"},
            },
        }
        ctx["product_schema_json"] = json.dumps(schema_obj, ensure_ascii=False)
    else:
        ctx["product_schema_json"] = ""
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


@app.get("/reset-password", response_class=HTMLResponse)
async def page_reset_password(request: Request):
    ctx = await _base_ctx(
        request,
        "reset_password",
        "Reset Password | KRANTI BEEJ",
        "Set a new password for your KRANTI BEEJ account using your secure time-limited reset link.",
    )
    return templates.TemplateResponse(request=request, name="reset_password.html", context=ctx)


CROP_GUIDES = {
    "wheat": {
        "slug": "wheat",
        "title_en": "Wheat Cultivation & Seeds",
        "title_hi": "गेहूँ की खेती",
        "season_label": "RABI CROP GUIDE • रबी फसल मार्गदर्शन",
        "meta_title": "गेहूँ के बीज रीवा व गेहूँ की खेती मार्गदर्शन | KRANTI BEEJ Rewa",
        "meta_desc": "रीवा और मध्य प्रदेश में गेहूँ की खेती, प्रमाणित गेहूँ के बीज, सिंचाई की क्रांतिक अवस्थाएं और संतुलित खाद प्रबंधन की जानकारी — क्रान्ति बीज – कृषि सेवा केन्द्र, रीवा।",
        "h1": "गेहूँ की खेती और बीज मार्गदर्शन (Wheat Seeds & Care in Rewa)",
        "hero_desc": "रीवा एवं विंध्य क्षेत्र में समय पर बुवाई, प्रमाणित गेहूँ के बीज चयन, सिंचाई प्रबंधन और संतुलित पोषण के लिए व्यावहारिक मार्गदर्शन।",
        "sec1_title": "1. रीवा में गेहूँ की बुवाई और बीज चयन",
        "sec1_body_hi": "मध्य प्रदेश और रीवा जिले में गेहूँ की समय से बुवाई के लिए नवंबर का महीना सबसे उपयुक्त माना जाता है। हमेशा सीलबंद, प्रमाणित और अपनी सिंचाई सुविधा (सिंचित या अर्ध-सिंचित) के अनुसार उपयुक्त किस्म चुनें।",
        "sec1_body_en": "In District Rewa and Madhya Pradesh, timely wheat sowing is typically carried out in November. Choose certified seeds matched to your irrigation availability and soil type.",
        "sec2_title": "2. गेहूँ में सिंचाई की प्रमुख अवस्थाएं",
        "sec2_points": [
            "पहली सिंचाई (ताज मूल / CRI अवस्था): बुवाई के 20 से 25 दिन बाद — सबसे महत्वपूर्ण सिंचाई।",
            "दूसरी सिंचाई (कल्ले फूटने की अवस्था): बुवाई के 40 से 45 दिन बाद।",
            "तीसरी एवं चौथी सिंचाई: 60–65 दिन (गाँठ बनने) और 80–85 दिन (फूल/बाली निकलने की अवस्था)।",
            "पाँचवीं सिंचाई: 100–105 दिन (दाना भरने/दूधिया अवस्था) में हल्की सिंचाई।",
        ],
        "sec3_title": "3. संतुलित खाद और मृदा पोषण",
        "sec3_points": [
            "उर्वरक की सटीक मात्रा हमेशा मृदा परीक्षण (Soil Health Card) के आधार पर तय करें।",
            "फॉस्फोरस व पोटाश प्रायः बुवाई के समय और नाइट्रोजन (यूरिया) को पहली व दूसरी सिंचाई पर विभाजित कर दिया जाता है।",
            "मिट्टी की उर्वरा शक्ति के लिए गोबर खाद या वर्मीकम्पोस्ट का संतुलित उपयोग लाभकारी है।",
        ],
        "sec4_title": "4. खरपतवार व सुरक्षित फसल देखभाल",
        "sec4_points": [
            "शुरुआती 30–40 दिनों में खेत को खरपतवार से मुक्त रखना जड़ों और कल्लों के विकास के लिए आवश्यक है।",
            "पीले रतुआ या पत्ती धब्बे के लक्षण दिखने पर तुरंत कृषि विशेषज्ञ या केवीके रीवा से पुष्टि करवाएं।",
            "किसी भी कृषि दवा का उपयोग केवल आधिकारिक उत्पाद लेबल और सुरक्षा उपायों के अनुसार ही करें।",
        ],
        "shop_category": "wheat-seeds",
        "shop_cta": "गेहूँ के बीज देखें (Wheat Seeds)",
    },
    "paddy": {
        "slug": "paddy",
        "title_en": "Paddy Cultivation & Seeds",
        "title_hi": "धान की खेती",
        "season_label": "KHARIF CROP GUIDE • खरीफ फसल मार्गदर्शन",
        "meta_title": "धान के बीज रीवा व धान की खेती मार्गदर्शन | KRANTI BEEJ Rewa",
        "meta_desc": "रीवा में धान के बीज, नर्सरी प्रबंधन, रोपाई, जल प्रबंधन और सुरक्षित फसल देखभाल की व्यावहारिक जानकारी — क्रान्ति बीज – कृषि सेवा केन्द्र, रीवा।",
        "h1": "धान की खेती और बीज मार्गदर्शन (Paddy Seeds & Care in Rewa)",
        "hero_desc": "खरीफ मौसम में धान की स्वस्थ नर्सरी, प्रमाणित धान के बीज, संतुलित खाद और एकीकृत कीट प्रबंधन (IPM) की उपयोगी जानकारी।",
        "sec1_title": "1. धान नर्सरी और बीज चयन",
        "sec1_body_hi": "रीवा क्षेत्र में मानसून और सिंचाई की स्थिति के अनुसार कम, मध्यम या लंबी अवधि वाले प्रमाणित धान के बीज चुनें। स्वस्थ नर्सरी सामान्यतः 20 से 30 दिनों में रोपाई के लिए तैयार हो जाती है।",
        "sec1_body_en": "Select certified paddy varieties suited to your field's water availability and duration preference. Healthy seedlings are generally ready for transplanting in 20–30 days.",
        "sec2_title": "2. रोपाई और जल प्रबंधन",
        "sec2_points": [
            "खेत की अच्छी तैयारी और समतलीकरण से पानी व खाद का समान वितरण होता है।",
            "कल्ले फूटने, गभोट (panicle initiation) और फूल आने की अवस्था में खेत में पर्याप्त नमी बनाए रखें।",
            "भारी बारिश होने पर अतिरिक्त पानी की निकासी की व्यवस्था रखें ताकि जड़ें स्वस्थ रहें।",
        ],
        "sec3_title": "3. खाद और सूक्ष्म पोषक तत्व",
        "sec3_points": [
            "मृदा परीक्षण के आधार पर नाइट्रोजन, फॉस्फोरस और पोटाश का संतुलित प्रयोग करें।",
            "धान में ज़िंक की कमी के लक्षण (खैरा रोग जैसे भूरे धब्बे) दिखने पर कृषि विशेषज्ञ से जांच करवाएं।",
            "अत्यधिक नाइट्रोजन से बचें क्योंकि इससे पत्तियाँ कोमल होकर कीटों को आकर्षित कर सकती हैं।",
        ],
        "sec4_title": "4. रोग एवं कीट निगरानी (IPM)",
        "sec4_points": [
            "सप्ताह में दो बार खेत का निरीक्षण करें—तना छेदक, पत्ती लपेटक या भूरा माहू के शुरुआती लक्षण पहचानें।",
            "मेड़ें साफ रखें और प्रकाश प्रपंच / फेरोमोन ट्रैप जैसे सुरक्षित IPM उपाय अपनाएं।",
            "किसी भी कीटनाशक या फफूंदनाशक का उपयोग केवल लेबल निर्देशों और विशेषज्ञ सलाह के अनुसार करें।",
        ],
        "shop_category": "paddy-seeds",
        "shop_cta": "धान के बीज देखें (Paddy Seeds)",
    },
    "gram": {
        "slug": "gram",
        "title_en": "Gram (Chana) Cultivation",
        "title_hi": "चना की खेती",
        "season_label": "RABI PULSE GUIDE • रबी दलहन मार्गदर्शन",
        "meta_title": "चना की खेती व बीज मार्गदर्शन रीवा | KRANTI BEEJ Rewa",
        "meta_desc": "रीवा और मध्य प्रदेश में चना की बुवाई, जल निकासी, जैविक पोषण और फली छेदक निगरानी की जानकारी — क्रान्ति बीज – कृषि सेवा केन्द्र, रीवा।",
        "h1": "चना की खेती और फसल देखभाल (Gram / Chana Guide for Rewa)",
        "hero_desc": "रीवा क्षेत्र की दोमट एवं भारी मिट्टी में चना की स्वस्थ बढ़वार, उकठा बचाव और सुरक्षित फली देखभाल का व्यावहारिक मार्गदर्शन।",
        "sec1_title": "1. चना की बुवाई और मिट्टी की तैयारी",
        "sec1_body_hi": "चना रबी की प्रमुख दलहनी फसल है जिसे अच्छी जल निकासी वाली मिट्टी की आवश्यकता होती है। समय पर बुवाई और प्रमाणित बीज चयन से पौधों का अंकुरण एकसमान होता है।",
        "sec1_body_en": "Gram (Chana) thrives in well-drained soils during the Rabi season. Timely sowing with certified seed helps achieve uniform crop establishment.",
        "sec2_title": "2. सिंचाई और जल निकासी",
        "sec2_points": [
            "चने के खेत में पानी जमा न होने दें—अधिक पानी से जड़ सड़न और उकठा रोग का खतरा बढ़ता है।",
            "नमी कम होने पर फूल आने से पहले (बुवाई के 40–45 दिन बाद) और फली बनते समय हल्की सिंचाई उपयोगी होती है।",
            "फूल खिलने की चरम अवस्था में भारी सिंचाई से बचें।",
        ],
        "sec3_title": "3. पोषण और राइजोबियम उपयोग",
        "sec3_points": [
            "दलहनी फसल होने के कारण चना जड़ों में नाइट्रोजन स्थिरीकरण करता है; मृदा परीक्षण के अनुसार आधार खाद दें।",
            "कृषि विशेषज्ञ की सलाह से राइजोबियम और पीएसबी (PSB) जैविक उपचार जड़ों की सेहत में सहायक होता है।",
            "सल्फर व जैविक खाद का संतुलित उपयोग दाने की गुणवत्ता बढ़ाता है।",
        ],
        "sec4_title": "4. फली छेदक और उकठा निगरानी",
        "sec4_points": [
            "फसल चक्र अपनाएं और खेत में पक्षी बैठने के लिए टी-आकार की खूँटियाँ (bird perches) लगाएं।",
            "फूल व फली अवस्था में फेरोमोन ट्रैप से फली छेदक कीट की नियमित निगरानी करें।",
            "रासायनिक उपचार केवल आर्थिक क्षति स्तर और आधिकारिक लेबल निर्देशों के अनुसार ही करें।",
        ],
        "shop_category": "seeds",
        "shop_cta": "बीज श्रेणी देखें (Seeds)",
    },
    "mustard": {
        "slug": "mustard",
        "title_en": "Mustard (Sarson) Cultivation",
        "title_hi": "सरसों की खेती",
        "season_label": "RABI OILSEED GUIDE • रबी तिलहन मार्गदर्शन",
        "meta_title": "सरसों की खेती, बीज व पोषण मार्गदर्शन रीवा | KRANTI BEEJ Rewa",
        "meta_desc": "रीवा में सरसों की बुवाई का सही समय, सल्फर पोषण, सिंचाई और माहू निगरानी की जानकारी — क्रान्ति बीज – कृषि सेवा केन्द्र, रीवा।",
        "h1": "सरसों की खेती और पोषण मार्गदर्शन (Mustard / Sarson Guide for Rewa)",
        "hero_desc": "तिलहन फसल सरसों में संतुलित सल्फर पोषण, समय पर विरलीकरण, हल्की सिंचाई और सुरक्षित माहू प्रबंधन की उपयोगी जानकारी।",
        "sec1_title": "1. सरसों की बुवाई और पौध दूरी",
        "sec1_body_hi": "रीवा और मध्य प्रदेश में सरसों की बुवाई प्रायः अक्टूबर के मध्य से नवंबर के प्रथम सप्ताह तक की जाती है। घने पौधे होने पर बुवाई के 15–20 दिन बाद विरलीकरण (thinning) करने से शाखाएं अच्छी निकलती हैं।",
        "sec1_body_en": "Mustard in Rewa is generally sown from mid-October to early November. Timely thinning 15–20 days after sowing supports strong branching and airflow.",
        "sec2_title": "2. सिंचाई प्रबंधन",
        "sec2_points": [
            "पहली सिंचाई: बुवाई के 30–35 दिन बाद (शाखाएं व फूल बनने से पहले)।",
            "दूसरी सिंचाई: बुवाई के 60–65 दिन बाद (फलियाँ व दाना भरते समय)।",
            "सर्दियों में पाले की आशंका होने पर हल्की सिंचाई फसल को ठंड से बचाने में सहायक होती है।",
        ],
        "sec3_title": "3. सल्फर और संतुलित उर्वरक",
        "sec3_points": [
            "सरसों तिलहन फसल है, इसलिए मृदा परीक्षण के अनुसार सल्फर युक्त पोषण तेल की गुणवत्ता के लिए महत्वपूर्ण है।",
            "संतुलित नाइट्रोजन, फॉस्फोरस और पोटाश का उपयोग मिट्टी जांच रिपोर्ट के अनुसार करें।",
            "बुवाई पूर्व खेत में अच्छी सड़ी गोबर खाद मिलाना मिट्टी की नमी बनाए रखता है।",
        ],
        "sec4_title": "4. माहू (चेपा) व पाला सतर्कता",
        "sec4_points": [
            "कोहरे और बादल वाले मौसम में कोमल टहनियों पर माहू (Aphids) की नियमित जांच करें।",
            "खेत में पीले चिपचिपे प्रपंच (yellow sticky traps) लगाकर कीट की शुरुआती पहचान करें।",
            "फूल अवस्था में मधुमक्खियों की सुरक्षा हेतु दोपहर में छिड़काव न करें और केवल लेबल-निर्देशित सलाह अपनाएं।",
        ],
        "shop_category": "crop-nutrition",
        "shop_cta": "फसल पोषण व बीज देखें",
    },
}


@app.get("/crops/{crop_slug}", response_class=HTMLResponse)
async def page_crop_guide(request: Request, crop_slug: str):
    guide = CROP_GUIDES.get(crop_slug.lower().strip())
    if not guide:
        raise HTTPException(status_code=404, detail="Crop guide not found.")
    ctx = await _base_ctx(
        request,
        "crop_solutions",
        guide["meta_title"],
        guide["meta_desc"],
    )
    ctx["crop"] = guide
    return templates.TemplateResponse(request=request, name="crop_page.html", context=ctx)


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
