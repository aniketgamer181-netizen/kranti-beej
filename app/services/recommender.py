"""AI Smart Product Recommendation Engine for KRANTI BEEJ.

Strict Rules:
- Recommends ONLY actual available products (is_active=True, is_demo!=True, stock>0,
  availability in ['in_stock', 'limited']) from the live KRANTI BEEJ database.
- Never recommends unavailable/out-of-stock products as available.
- Never invents prices, brands, stock, dosages, or guaranteed yield/cure claims.
- For pesticides, fungicides, herbicides, and fertilizers, uses ONLY verified
  shopkeeper-entered product-label instructions (never invents application doses).
"""
import asyncio
import json
from typing import Any, Dict, List, Optional

from app.config import settings
from app.database import db_manager
from app.services.ai_assistant import _call_gemini, _call_openai

PROTECTED_INPUT_CATEGORIES = {
    "pesticides",
    "fungicides",
    "herbicides",
    "fertilizers",
    "crop-nutrition",
}

REQUIREMENT_TO_CATEGORIES = {
    "seeds": ["seeds", "paddy-seeds", "wheat-seeds"],
    "paddy": ["paddy-seeds", "seeds"],
    "wheat": ["wheat-seeds", "seeds"],
    "fertilizers": ["fertilizers", "crop-nutrition", "organic-products"],
    "nutrition": ["crop-nutrition", "fertilizers", "organic-products"],
    "pest_control": ["pesticides", "organic-products"],
    "disease_control": ["fungicides", "organic-products"],
    "weed_control": ["herbicides"],
    "organic": ["organic-products", "crop-nutrition"],
    "equipment": ["agricultural-equipment"],
}

ADVISORY_EN = (
    "Informed Choice Advisory: Recommendations below are strictly filtered from currently available "
    "KRANTI BEEJ store inventory. We do not guarantee crop yields or disease cures. For fertilizers, "
    "pesticides, fungicides, and herbicides, always follow verified manufacturer product-label instructions "
    "and consult a qualified agricultural expert or KVK Rewa."
)
ADVISORY_HI = (
    "कृषि मार्गदर्शन सूचना: नीचे दिए गए सुझाव केवल KRANTI BEEJ में वर्तमान में उपलब्ध वास्तविक उत्पादों पर आधारित हैं। "
    "हम किसी भी फसल उपज या रोग-निवारण की गारंटी नहीं देते। खाद, कीटनाशक, फफूंदनाशक व खरपतवारनाशी का प्रयोग "
    "हमेशा उत्पाद के आधिकारिक लेबल निर्देशों और कृषि विशेषज्ञ / केवीके रीवा की सलाह के अनुसार करें।"
)


def _norm_tokens(text: str) -> List[str]:
    return [t.strip().lower() for t in text.replace("/", ",").replace("|", ",").split(",") if t.strip()]


def _score_product(prod: Dict[str, Any], req: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic, transparent relevance scoring using ONLY real DB fields."""
    score = 0
    reasons_en: List[str] = []
    reasons_hi: List[str] = []

    cat = (prod.get("category_slug") or "").lower()
    crop_q = (req.get("crop") or "").strip().lower()
    req_key = (req.get("requirement") or "").strip().lower()
    stage_q = (req.get("crop_stage") or "").strip().lower()
    budget = req.get("budget_max")

    # 1. Category / requirement match
    target_cats = REQUIREMENT_TO_CATEGORIES.get(req_key, [])
    if cat in target_cats:
        score += 45
        reasons_en.append(f"Matches your farming requirement ({cat.replace('-', ' ').title()})")
        reasons_hi.append(f"आपकी खेती की आवश्यकता ({cat.replace('-', ' ')}) के अनुरूप श्रेणी")
    elif req_key and req_key in cat:
        score += 35
        reasons_en.append("Matches your selected product requirement")
        reasons_hi.append("आपकी चुनी गई आवश्यकता से मेल खाता है")

    # 2. Crop match (from shopkeeper suitable_crops, name, or description)
    suitable_crops = [c.lower() for c in (prod.get("suitable_crops") or [])]
    searchable = " ".join(
        [
            prod.get("name_en", ""),
            prod.get("name_hi", ""),
            prod.get("description_en", ""),
            prod.get("description_hi", ""),
            cat,
            " ".join(suitable_crops),
        ]
    ).lower()

    crop_aliases = {
        "paddy": ["paddy", "rice", "धान"],
        "wheat": ["wheat", "गेहूँ", "गेहूं"],
        "gram": ["gram", "chana", "चना", "pulse", "दलहन"],
        "mustard": ["mustard", "sarson", "सरसों", "oilseed"],
        "vegetables": ["vegetable", "sabji", "सब्जी", "tomato", "potato", "onion"],
    }
    matched_crop = False
    if crop_q:
        terms = crop_aliases.get(crop_q, [crop_q])
        if any(t in searchable for t in terms) or "all" in suitable_crops:
            score += 35
            matched_crop = True
            reasons_en.append(f"Listed as suitable for {req.get('crop')} cultivation")
            reasons_hi.append(f"{req.get('crop')} फसल के लिए उपयुक्त सूचीबद्ध")

    # 3. Crop stage match
    prod_stages = [s.lower() for s in (prod.get("crop_stages") or [])]
    if stage_q and (stage_q in prod_stages or "all" in prod_stages):
        score += 15
        reasons_en.append(f"Relevant for the {stage_q.replace('_', ' ')} crop stage")
        reasons_hi.append(f"फसल की वर्तमान अवस्था ({stage_q.replace('_', ' ')}) के लिए उपयोगी")

    # 4. Budget fit
    price = float(prod.get("price", 0))
    disc_price = prod.get("discount_price")
    disc = float(prod.get("discount_percent", 0))
    if disc_price is not None and float(disc_price) > 0 and price > 0 and float(disc_price) < price:
        final_price = round(float(disc_price), 2)
    elif price > 0 and disc > 0:
        final_price = round(price * (1 - disc / 100.0), 2)
    else:
        final_price = price

    if budget is not None and budget > 0:
        if final_price <= budget:
            score += 15
            reasons_en.append(f"Within your specified budget (₹{final_price:,.0f} ≤ ₹{budget:,.0f})")
            reasons_hi.append(f"आपके निर्धारित बजट (₹{budget:,.0f}) के भीतर उपलब्ध")
        else:
            score -= 30  # Penalize over-budget items

    # 5. Availability transparency
    stock = int(prod.get("stock", 0))
    avail = prod.get("availability", "in_stock")
    if avail == "in_stock":
        reasons_en.append(f"Currently in stock at KRANTI BEEJ ({stock} unit(s) available)")
        reasons_hi.append(f"क्रान्ति बीज स्टोर में वर्तमान में उपलब्ध ({stock} यूनिट स्टॉक)")
    elif avail == "limited":
        reasons_en.append(f"Currently available in limited stock ({stock} unit(s) left)")
        reasons_hi.append(f"सीमित स्टॉक में उपलब्ध ({stock} यूनिट शेष)")

    if not reasons_en:
        reasons_en.append("Currently available in KRANTI BEEJ store inventory")
        reasons_hi.append("क्रान्ति बीज स्टोर में वर्तमान में उपलब्ध")

    return {
        "score": score,
        "final_price": final_price,
        "matched_crop": matched_crop,
        "reasons_en": reasons_en,
        "reasons_hi": reasons_hi,
    }


async def _optional_ai_summary(
    req: Dict[str, Any],
    recommended: List[Dict[str, Any]],
    language: str,
) -> Optional[str]:
    """Optional LLM summary strictly grounded in the already-selected DB products."""
    if not (settings.GEMINI_API_KEY or settings.OPENAI_API_KEY) or not recommended:
        return None

    lang_label = "Hindi (हिंदी)" if language == "hi" else "English"
    compact_prods = [
        {
            "name": p["name_hi"] if language == "hi" else p["name_en"],
            "brand": p["brand"],
            "category": p["category_slug"],
            "price_inr": p["final_price"],
            "unit": p["unit"],
            "availability": p["availability"],
            "label_instructions": p.get("label_instructions", ""),
        }
        for p in recommended
    ]
    prompt = (
        f"Reply in {lang_label} in 3-4 short helpful sentences for a farmer.\n"
        f"Farmer Context: Crop={req.get('crop')}, Location={req.get('location')}, "
        f"Requirement={req.get('requirement')}, Stage={req.get('crop_stage')}, Budget={req.get('budget_max')}.\n"
        f"ONLY mention these exact available store products (do NOT invent any other product, price, brand, dosage, yield guarantee, or cure claim):\n"
        f"{json.dumps(compact_prods, ensure_ascii=False)}\n"
        f"Help the farmer compare them calmly without pressuring them to buy."
    )
    try:
        if settings.GEMINI_API_KEY:
            return await _call_gemini(prompt)
        return await _call_openai(prompt)
    except Exception:
        return None


async def recommend_products(req: Dict[str, Any]) -> Dict[str, Any]:
    """Query live available products and return ranked, explained, comparable recommendations."""
    language = "hi" if req.get("language") == "hi" else "en"
    budget = req.get("budget_max")

    # STRICT availability filter: never recommend demo, inactive, out-of-stock, or zero-stock items
    all_docs = await db_manager.db["products"].find(
        {
            "is_active": True,
            "is_demo": {"$ne": True},
            "availability": {"$in": ["in_stock", "limited"]},
        }
    ).to_list(500)

    available_docs = [d for d in all_docs if int(d.get("stock", 0)) > 0]

    scored_list = []
    for d in available_docs:
        meta = _score_product(d, req)
        # If budget is specified, do not recommend products exceeding budget
        if budget is not None and budget > 0 and meta["final_price"] > budget:
            continue
        if meta["score"] <= 0:
            continue

        cat = d.get("category_slug", "")
        ptype = (d.get("product_type") or "").strip().lower()
        is_protected = (cat in PROTECTED_INPUT_CATEGORIES) or (ptype in {"pesticide", "fertilizer"})
        verified_label = (d.get("label_instructions") or "").strip()
        if is_protected and not verified_label:
            label_note_en = (
                "Follow verified manufacturer product-label instructions for application rate and timing. "
                "Do not apply unverified dosages; consult a qualified agricultural expert or KVK Rewa."
            )
            label_note_hi = (
                "मात्रा और उपयोग विधि के लिए हमेशा उत्पाद के आधिकारिक लेबल निर्देशों का पालन करें। "
                "अप्रमाणित मात्रा का उपयोग न करें; कृषि विशेषज्ञ या केवीके रीवा से सलाह लें।"
            )
        else:
            label_note_en = verified_label
            label_note_hi = verified_label

        scored_list.append(
            {
                "score": meta["score"],
                "product": {
                    "id": d["_id"],
                    "slug": d.get("slug", d["_id"]),
                    "name_en": d.get("name_en", ""),
                    "name_hi": d.get("name_hi", "") or d.get("name_en", ""),
                    "category_slug": cat,
                    "brand": d.get("brand", ""),
                    "price": float(d.get("price", 0)),
                    "discount_percent": float(d.get("discount_percent", 0)),
                    "final_price": meta["final_price"],
                    "unit": d.get("unit", ""),
                    "stock": int(d.get("stock", 0)),
                    "availability": d.get("availability", "in_stock"),
                    "image": d.get("image", "/static/images/cat-seeds.jpg"),
                    "description_en": d.get("description_en", ""),
                    "description_hi": d.get("description_hi", "") or d.get("description_en", ""),
                    "specifications": d.get("specifications") or {},
                    "suitable_crops": d.get("suitable_crops") or [],
                    "crop_stages": d.get("crop_stages") or [],
                    "label_instructions": label_note_hi if language == "hi" else label_note_en,
                    "safety_precautions": d.get("safety_precautions", ""),
                    "is_regulated_input": is_protected,
                },
                "why_en": meta["reasons_en"],
                "why_hi": meta["reasons_hi"],
            }
        )

    scored_list.sort(key=lambda x: (-x["score"], x["product"]["final_price"]))
    top = scored_list[:6]

    recommendations = [
        {
            **item["product"],
            "match_score": item["score"],
            "why_recommended": item["why_hi"] if language == "hi" else item["why_en"],
        }
        for item in top
    ]

    ai_summary = await _optional_ai_summary(req, recommendations, language)
    if not ai_summary:
        if recommendations:
            if language == "hi":
                ai_summary = (
                    f"आपकी फसल ({req.get('crop')}), स्थान ({req.get('location')}) और आवश्यकता के आधार पर "
                    f"KRANTI BEEJ स्टोर में वर्तमान में उपलब्ध {len(recommendations)} उपयुक्त उत्पाद चुने गए हैं। "
                    f"आप नीचे दिए गए 'तुलना करें' विकल्प से उत्पादों की सीधी तुलना कर सकते हैं।"
                )
            else:
                ai_summary = (
                    f"Based on your crop ({req.get('crop')}), location ({req.get('location')}), and farming requirement, "
                    f"we found {len(recommendations)} currently available product(s) in KRANTI BEEJ store inventory. "
                    f"You can select products below to compare specifications, verified label notes, and prices side by side."
                )
        else:
            if language == "hi":
                ai_summary = (
                    f"क्षमा करें, वर्तमान में आपकी फसल ({req.get('crop')}), आवश्यकता और बजट के अनुरूप "
                    f"कोई उपलब्ध उत्पाद ऑनलाइन स्टॉक में सूचीबद्ध नहीं मिला। हम अनुपलब्ध या काल्पनिक उत्पाद नहीं दिखाते। "
                    f"ताज़ा स्टोर उपलब्धता के लिए कृपया 9009397520 पर व्हाट्सएप या कॉल करें।"
                )
            else:
                ai_summary = (
                    f"No currently in-stock products in our online catalogue matched your exact crop ({req.get('crop')}), "
                    f"requirement, and budget. We never recommend unavailable items or invent products. "
                    f"Please message KRANTI BEEJ on WhatsApp (9009397520) to check fresh in-store availability."
                )

    return {
        "summary": ai_summary,
        "count": len(recommendations),
        "recommendations": recommendations,
        "advisory": ADVISORY_HI if language == "hi" else ADVISORY_EN,
        "total_available_catalogue": len(available_docs),
    }
