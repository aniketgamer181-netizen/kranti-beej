"""Database layer: MongoDB (Motor) primary with resilient local JSON fallback."""
import asyncio
import copy
import json
import logging
import re
import time
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from motor.motor_asyncio import AsyncIOMotorClient

from app.config import BASE_DIR, settings
from app.security import hash_password

try:
    import certifi
except ImportError:
    certifi = None

logger = logging.getLogger("kranti_beej.db")

LOCAL_DB_PATH = BASE_DIR / "data" / "local_db.json"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9\s-]", "", text).strip().lower()
    s = re.sub(r"[\s_-]+", "-", s)
    return s or f"item-{uuid.uuid4().hex[:6]}"


# ---------------------------------------------------------------------------
# Lightweight MongoDB-compatible local JSON collection (fallback when mongod
# is not running locally; switches automatically to real MongoDB when up).
# ---------------------------------------------------------------------------
class LocalCursor:
    def __init__(self, docs: List[Dict[str, Any]]):
        self._docs = docs

    def sort(self, key: str, direction: int = 1):
        reverse = direction == -1
        self._docs.sort(key=lambda d: (d.get(key) is None, d.get(key, "")), reverse=reverse)
        return self

    def limit(self, n: int):
        self._docs = self._docs[:n]
        return self

    async def to_list(self, length: Optional[int] = None) -> List[Dict[str, Any]]:
        if length is None:
            return copy.deepcopy(self._docs)
        return copy.deepcopy(self._docs[:length])


def _match_query(doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
    for k, v in query.items():
        if k == "$or":
            if not any(_match_query(doc, sub) for sub in v):
                return False
            continue
        val = doc.get(k)
        if isinstance(v, dict):
            for op, target in v.items():
                if op == "$regex":
                    flags = re.IGNORECASE if "i" in v.get("$options", "") else 0
                    if not isinstance(val, str) or not re.search(target, val, flags):
                        return False
                elif op == "$gte":
                    if val is None or val < target:
                        return False
                elif op == "$lte":
                    if val is None or val > target:
                        return False
                elif op == "$in":
                    if val not in target:
                        return False
                elif op == "$ne":
                    if val == target:
                        return False
        else:
            if val != v:
                return False
    return True


class LocalCollection:
    def __init__(self, store: "LocalDatabase", name: str):
        self._store = store
        self._name = name

    def _rows(self) -> List[Dict[str, Any]]:
        return self._store.data.setdefault(self._name, [])

    async def find_one(self, query: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        for doc in self._rows():
            if _match_query(doc, query):
                return copy.deepcopy(doc)
        return None

    def find(self, query: Optional[Dict[str, Any]] = None) -> LocalCursor:
        q = query or {}
        matched = [copy.deepcopy(d) for d in self._rows() if _match_query(d, q)]
        return LocalCursor(matched)

    async def count_documents(self, query: Optional[Dict[str, Any]] = None) -> int:
        q = query or {}
        return sum(1 for d in self._rows() if _match_query(d, q))

    async def insert_one(self, doc: Dict[str, Any]):
        new_doc = copy.deepcopy(doc)
        new_doc.setdefault("_id", uuid.uuid4().hex)
        async with self._store.lock:
            self._rows().append(new_doc)
            self._store.save()
        return type("InsertOneResult", (), {"inserted_id": new_doc["_id"]})()

    async def insert_many(self, docs: List[Dict[str, Any]]):
        async with self._store.lock:
            for d in docs:
                nd = copy.deepcopy(d)
                nd.setdefault("_id", uuid.uuid4().hex)
                self._rows().append(nd)
            self._store.save()

    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False):
        async with self._store.lock:
            rows = self._rows()
            for idx, doc in enumerate(rows):
                if _match_query(doc, query):
                    if "$set" in update:
                        doc.update(copy.deepcopy(update["$set"]))
                    if "$addToSet" in update:
                        for k, v in update["$addToSet"].items():
                            arr = doc.setdefault(k, [])
                            if v not in arr:
                                arr.append(v)
                    if "$pull" in update:
                        for k, v in update["$pull"].items():
                            arr = doc.setdefault(k, [])
                            doc[k] = [item for item in arr if item != v]
                    rows[idx] = doc
                    self._store.save()
                    return type("UpdateResult", (), {"matched_count": 1, "modified_count": 1})()
            if upsert:
                new_doc = copy.deepcopy(query)
                new_doc.setdefault("_id", uuid.uuid4().hex)
                if "$set" in update:
                    new_doc.update(copy.deepcopy(update["$set"]))
                rows.append(new_doc)
                self._store.save()
                return type("UpdateResult", (), {"matched_count": 0, "modified_count": 1})()
        return type("UpdateResult", (), {"matched_count": 0, "modified_count": 0})()

    async def delete_one(self, query: Dict[str, Any]):
        async with self._store.lock:
            rows = self._rows()
            for idx, doc in enumerate(rows):
                if _match_query(doc, query):
                    rows.pop(idx)
                    self._store.save()
                    return type("DeleteResult", (), {"deleted_count": 1})()
        return type("DeleteResult", (), {"deleted_count": 0})()


class LocalDatabase:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = asyncio.Lock()
        self.data: Dict[str, List[Dict[str, Any]]] = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                self.data = {}

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def __getitem__(self, name: str) -> LocalCollection:
        return LocalCollection(self, name)


def _safe_host_from_uri(uri: str) -> str:
    """Extract only scheme + host without exposing username or password."""
    try:
        parsed = urllib.parse.urlparse(uri)
        return f"{parsed.scheme}://{parsed.hostname or 'unknown'}"
    except Exception:
        return "unknown"


# ---------------------------------------------------------------------------
# Database Manager
# ---------------------------------------------------------------------------
class DatabaseManager:
    def __init__(self):
        self.client: Optional[AsyncIOMotorClient] = None
        self.db: Any = None
        self.mode: str = "uninitialized"
        self.safe_target: str = ""
        self.last_error: Optional[str] = None

    async def connect(self):
        uri = (settings.MONGODB_URI or "").strip()
        self.safe_target = _safe_host_from_uri(uri)
        is_prod = settings.APP_ENV.strip().lower() == "production"
        fallback_allowed = (not is_prod) and bool(settings.ALLOW_LOCAL_JSON_FALLBACK)

        if not uri:
            msg = "MONGODB_URI is empty."
            self.last_error = msg
            if not fallback_allowed:
                raise RuntimeError(f"{msg} Local JSON fallback is disabled in {settings.APP_ENV} mode.")
        else:
            try:
                is_local = "localhost" in uri or "127.0.0.1" in uri
                timeout_ms = 2000 if is_local else 8000
                client_kwargs: Dict[str, Any] = {
                    "serverSelectionTimeoutMS": timeout_ms,
                    "connectTimeoutMS": timeout_ms,
                    "retryWrites": True,
                }
                if uri.startswith("mongodb+srv://") and certifi is not None:
                    client_kwargs["tlsCAFile"] = certifi.where()

                client = AsyncIOMotorClient(uri, **client_kwargs)
                await client.admin.command("ping")
                self.client = client
                self.db = client[settings.MONGODB_DB_NAME]
                self.mode = "mongodb"
                self.last_error = None
                await self._ensure_indexes()
                logger.info(
                    "Connected to MongoDB (%s / db=%s).",
                    self.safe_target,
                    settings.MONGODB_DB_NAME,
                )
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {str(exc)[:220]}"
                if not fallback_allowed:
                    logger.critical(
                        "MongoDB connection failed (%s) and local JSON fallback is DISABLED (APP_ENV=%s).",
                        self.safe_target,
                        settings.APP_ENV,
                    )
                    raise RuntimeError(
                        f"Failed to connect to MongoDB ({self.safe_target}) and local JSON fallback is disabled."
                    ) from exc

                logger.warning(
                    "MongoDB not reachable at %s (%s). Using development local JSON fallback at %s.",
                    self.safe_target,
                    type(exc).__name__,
                    LOCAL_DB_PATH,
                )
                self.db = LocalDatabase(LOCAL_DB_PATH)
                self.mode = "local_json_fallback"

        if self.db is None:
            self.db = LocalDatabase(LOCAL_DB_PATH)
            self.mode = "local_json_fallback"

        await self.seed_initial_data()

    async def _ensure_indexes(self):
        if self.mode != "mongodb":
            return
        try:
            await self.db["users"].create_index("email", unique=True)
            await self.db["products"].create_index("slug", unique=True)
            await self.db["categories"].create_index("slug", unique=True)
            await self.db["orders"].create_index("order_code", unique=True)
        except Exception as exc:
            logger.warning("Index creation notice: %s", exc)

    async def health_check(self) -> Dict[str, Any]:
        """Live database health report (never exposes credentials)."""
        collections = [
            "shop_info", "users", "categories", "products", "banners",
            "offers", "orders", "reviews", "enquiries", "newsletter", "backup_history",
        ]
        counts: Dict[str, int] = {}
        latency_ms: Optional[float] = None
        connected = False

        if self.mode == "mongodb" and self.client is not None:
            try:
                t0 = time.perf_counter()
                await self.client.admin.command("ping")
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                connected = True
                for c in collections:
                    counts[c] = await self.db[c].count_documents({})
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                connected = False
        elif self.db is not None:
            for c in collections:
                counts[c] = await self.db[c].count_documents({})

        return {
            "status": "ok" if (connected or self.mode == "local_json_fallback") else "error",
            "db_mode": self.mode,
            "mongodb_connected": connected,
            "db_name": settings.MONGODB_DB_NAME,
            "target": self.safe_target,
            "latency_ms": latency_ms,
            "app_env": settings.APP_ENV,
            "production_fallback_blocked": True,
            "collections": counts,
            "last_error": None if connected else self.last_error,
        }

    async def close(self):
        if self.client:
            self.client.close()

    async def seed_initial_data(self):
        """Seed verified business info, 10 required categories, hero banner, and admin account."""
        # 1. Shop Information (Verified Business Info — NO village name)
        shop_col = self.db["shop_info"]
        if await shop_col.count_documents({}) == 0:
            await shop_col.insert_one(
                {
                    "_id": "primary",
                    "brand_name": "KRANTI BEEJ",
                    "hindi_name": "क्रान्ति बीज",
                    "business_type": "Kranti E Fasal Krishi Seva Kendra",
                    "proprietor": "Sachin Singh",
                    "contact_number": "9009397520",
                    "whatsapp_number": "919009397520",
                    "address_hi": "बीड़ा सेमरिया रोड, जे.जे. कॉन्वेंट स्कूल के बगल में, जिला रीवा, मध्य प्रदेश।",
                    "address_en": "Beeda Semaria Road, Next to J.J. Convent School, District Rewa, Madhya Pradesh",
                    "announcement_en": "Kranti E Fasal Krishi Seva Kendra, Rewa • Quality Seeds & Agri Guidance • Call / WhatsApp: 9009397520",
                    "announcement_hi": "क्रान्ति ई-फसल कृषि सेवा केंद्र, रीवा • विश्वसनीय बीज एवं कृषि मार्गदर्शन • कॉल / व्हाट्सएप: 9009397520",
                    "store_hours_en": "Monday – Sunday: 8:00 AM – 8:00 PM",
                    "store_hours_hi": "सोमवार – रविवार: सुबह 8:00 बजे – रात 8:00 बजे",
                    "weather_location_name": settings.WEATHER_LOCATION_NAME,
                    "weather_lat": settings.WEATHER_LAT,
                    "weather_lon": settings.WEATHER_LON,
                    "updated_at": utc_now_iso(),
                }
            )

        # 2. Bootstrap Admin Account (from env vars)
        users_col = self.db["users"]
        if settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD:
            existing_admin = await users_col.find_one({"email": settings.ADMIN_EMAIL.lower()})
            if not existing_admin:
                await users_col.insert_one(
                    {
                        "_id": uuid.uuid4().hex,
                        "name": settings.ADMIN_NAME or "Sachin Singh",
                        "email": settings.ADMIN_EMAIL.lower(),
                        "phone": "9009397520",
                        "password_hash": hash_password(settings.ADMIN_PASSWORD),
                        "role": "admin",
                        "address": "Beeda Semaria Road, Next to J.J. Convent School, District Rewa, Madhya Pradesh",
                        "wishlist": [],
                        "created_at": utc_now_iso(),
                    }
                )

        # 3. Ten Required Product Categories
        cat_col = self.db["categories"]
        if await cat_col.count_documents({}) == 0:
            categories = [
                {
                    "_id": "cat-seeds",
                    "slug": "seeds",
                    "name_en": "Seeds",
                    "name_hi": "बीज",
                    "description_en": "Certified Kharif, Rabi and vegetable seeds for dependable germination.",
                    "description_hi": "अच्छे अंकुरण के लिए खरीफ, रबी और सब्जी के गुणवत्तापूर्ण बीज।",
                    "image": "/static/images/cat-seeds.jpg",
                    "display_order": 1,
                    "is_active": True,
                },
                {
                    "_id": "cat-paddy-seeds",
                    "slug": "paddy-seeds",
                    "name_en": "Paddy Seeds",
                    "name_hi": "धान",
                    "description_en": "High-potential paddy seed varieties suited for Rewa and Vindhya soils.",
                    "description_hi": "रीवा और विंध्य क्षेत्र की मिट्टी के लिए उपयुक्त धान के बीज।",
                    "image": "/static/images/cat-seeds.jpg",
                    "display_order": 2,
                    "is_active": True,
                },
                {
                    "_id": "cat-wheat-seeds",
                    "slug": "wheat-seeds",
                    "name_en": "Wheat Seeds",
                    "name_hi": "गेहूँ",
                    "description_en": "Rabi season wheat seed options selected for grain quality and vigour.",
                    "description_hi": "रबी सीजन के लिए उन्नत गेहूँ के बीज।",
                    "image": "/static/images/cat-seeds.jpg",
                    "display_order": 3,
                    "is_active": True,
                },
                {
                    "_id": "cat-fertilizers",
                    "slug": "fertilizers",
                    "name_en": "Fertilizers",
                    "name_hi": "खाद",
                    "description_en": "Balanced soil fertilizers and base nutrients for healthy root and crop growth.",
                    "description_hi": "फसल और जड़ों के संतुलित विकास के लिए आवश्यक खाद एवं उर्वरक।",
                    "image": "/static/images/cat-fertilizers.jpg",
                    "display_order": 4,
                    "is_active": True,
                },
                {
                    "_id": "cat-pesticides",
                    "slug": "pesticides",
                    "name_en": "Pesticides",
                    "name_hi": "कीटनाशक",
                    "description_en": "Crop protection solutions to be used strictly as per verified label directions.",
                    "description_hi": "लेबल निर्देशों के अनुसार सुरक्षित फसल सुरक्षा एवं कीटनाशक।",
                    "image": "/static/images/cat-protection.jpg",
                    "display_order": 5,
                    "is_active": True,
                },
                {
                    "_id": "cat-fungicides",
                    "slug": "fungicides",
                    "name_en": "Fungicides",
                    "name_hi": "फफूंदनाशक",
                    "description_en": "Protective and curative fungicide options for fungal disease management.",
                    "description_hi": "फफूंद जनित रोगों से फसल की सुरक्षा हेतु फफूंदनाशक।",
                    "image": "/static/images/cat-protection.jpg",
                    "display_order": 6,
                    "is_active": True,
                },
                {
                    "_id": "cat-herbicides",
                    "slug": "herbicides",
                    "name_en": "Herbicides",
                    "name_hi": "खरपतवार नियंत्रण",
                    "description_en": "Selective and pre-emergence weed control products with guidance.",
                    "description_hi": "फसल को खरपतवार से मुक्त रखने हेतु खरपतवार नियंत्रण उत्पाद।",
                    "image": "/static/images/cat-protection.jpg",
                    "display_order": 7,
                    "is_active": True,
                },
                {
                    "_id": "cat-organic",
                    "slug": "organic-products",
                    "name_en": "Organic Products",
                    "name_hi": "जैविक उत्पाद",
                    "description_en": "Natural compost, neem-based inputs and bio-enhancers for sustainable farming.",
                    "description_hi": "टिकाऊ खेती के लिए प्राकृतिक खाद, नीम आधारित और जैविक उत्पाद।",
                    "image": "/static/images/cat-organic.jpg",
                    "display_order": 8,
                    "is_active": True,
                },
                {
                    "_id": "cat-nutrition",
                    "slug": "crop-nutrition",
                    "name_en": "Crop Nutrition",
                    "name_hi": "फसल पोषण",
                    "description_en": "Micronutrients, foliar feeds and growth support for every crop stage.",
                    "description_hi": "फसल की हर अवस्था के लिए सूक्ष्म पोषक तत्व और फसल पोषण।",
                    "image": "/static/images/cat-nutrition.jpg",
                    "display_order": 9,
                    "is_active": True,
                },
                {
                    "_id": "cat-equipment",
                    "slug": "agricultural-equipment",
                    "name_en": "Agricultural Equipment",
                    "name_hi": "कृषि उपकरण",
                    "description_en": "Sprayers, hand tools and dependable farm equipment for daily fieldwork.",
                    "description_hi": "स्प्रेयर, कृषि औज़ार और खेती के दैनिक कार्यों के लिए उपयोगी उपकरण।",
                    "image": "/static/images/cat-equipment.jpg",
                    "display_order": 10,
                    "is_active": True,
                },
            ]
            await cat_col.insert_many(categories)

        # 4. Products & Offers are intentionally NOT pre-populated with fake/demo items.
        # The shopkeeper adds verified products, prices, stock, and offers via the Admin Dashboard.

        # 5. Banners
        banner_col = self.db["banners"]
        if await banner_col.count_documents({}) == 0:
            await banner_col.insert_one(
                {
                    "_id": "hero-primary",
                    "title_en": "Trusted Seeds & Modern Farming Care for Every Harvest",
                    "title_hi": "हर फसल के लिए विश्वसनीय बीज और आधुनिक कृषि सेवा",
                    "subtitle_en": "Kranti E Fasal Krishi Seva Kendra, Rewa — Quality agricultural inputs, seasonal crop guidance, and direct WhatsApp ordering.",
                    "subtitle_hi": "क्रान्ति ई-फसल कृषि सेवा केंद्र, रीवा — गुणवत्तापूर्ण कृषि उत्पाद, मौसमी फसल सलाह और सीधा व्हाट्सएप ऑर्डर अनुरोध।",
                    "image": "/static/images/hero-farmer.jpg",
                    "cta_text_en": "Shop Now",
                    "cta_text_hi": "उत्पाद देखें",
                    "cta_link": "/shop",
                    "placement": "hero",
                    "is_active": True,
                    "created_at": utc_now_iso(),
                }
            )


db_manager = DatabaseManager()
