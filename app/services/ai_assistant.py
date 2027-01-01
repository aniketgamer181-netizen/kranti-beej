"""AI Agriculture Assistant service (backend-only API integration with strict safety guardrails)."""
import asyncio
import base64
import json
import re
import urllib.request
from typing import Any, Dict, List, Optional

from app.config import settings
from app.database import db_manager
from app.services.whatsapp import build_click_to_chat_url

SYSTEM_SAFETY_PROMPT = """You are the AI Agriculture Assistant for KRANTI BEEJ (क्रान्ति बीज — Kranti E Fasal Krishi Seva Kendra, District Rewa, Madhya Pradesh, India).
You help Indian farmers in clear, respectful, practical Hindi or English (match the user's requested language).

STRICT MANDATORY SAFETY RULES:
1. NEVER make a definitive disease or pest diagnosis from an uploaded photo or short text alone. Always frame visual/symptom feedback as preliminary possibilities to verify in the field.
2. NEVER recommend specific chemical pesticide, fungicide, or herbicide dosages (ml/litre, g/acre) unless explicitly stating that the farmer MUST follow the verified manufacturer product label and local agricultural officer's recommendation.
3. NEVER invent pesticide brand names, fake product names, or unverified yield/miracle claims.
4. Always prioritize Integrated Pest Management (IPM), soil testing, clean seed selection, proper irrigation, and preventive agronomy first.
5. Whenever chemical crop protection might be considered, include safety precautions (gloves, mask, avoiding spraying in strong wind/rain/midday heat, respecting Pre-Harvest Interval, keeping away from children and water sources).
6. For severe crop damage or uncertain symptoms, recommend consulting a qualified local agricultural expert, Krishi Vigyan Kendra (KVK Rewa), or visiting Kranti E Fasal Krishi Seva Kendra (9009397520).
7. Keep answers structured, concise, farmer-friendly, and easy to read with bullet points.
"""

SAFETY_NOTICE_EN = (
    "Safety Notice: AI guidance is for general educational support only—not a definitive laboratory diagnosis. "
    "Always verify crop symptoms in person, follow official product label instructions for any input dosage, "
    "wear protective gear while spraying, and consult a qualified agricultural expert or KVK Rewa for critical crop decisions."
)
SAFETY_NOTICE_HI = (
    "सुरक्षा सूचना: यह एआई सलाह केवल सामान्य कृषि जानकारी के लिए है—यह अंतिम रोग निदान नहीं है। "
    "किसी भी कृषि दवा का उपयोग हमेशा उत्पाद के आधिकारिक लेबल निर्देशों और कृषि विशेषज्ञ / केवीके रीवा की सलाह के अनुसार करें, "
    "तथा छिड़काव के समय दस्ताने और मास्क जैसे सुरक्षा उपाय अवश्य अपनाएं।"
)


def _post_json(url: str, payload: Dict[str, Any], headers: Dict[str, str], timeout: int = 25) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def _call_gemini(prompt: str, image_bytes: Optional[bytes] = None, mime_type: str = "image/jpeg") -> str:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
    )
    parts = [{"text": prompt}]
    if image_bytes:
        parts.append(
            {
                "inline_data": {
                    "mime_type": mime_type,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            }
        )
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_SAFETY_PROMPT}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 800},
    }
    raw = await asyncio.to_thread(
        _post_json, url, payload, {"Content-Type": "application/json"}
    )
    candidates = raw.get("candidates") or []
    if not candidates:
        raise RuntimeError("Empty AI response")
    out_parts = candidates[0].get("content", {}).get("parts") or []
    return "\n".join(p.get("text", "") for p in out_parts).strip()


async def _call_openai(prompt: str, image_bytes: Optional[bytes] = None, mime_type: str = "image/jpeg") -> str:
    url = "https://api.openai.com/v1/chat/completions"
    user_content: Any = prompt
    if image_bytes:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        user_content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
        ]
    payload = {
        "model": settings.OPENAI_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_SAFETY_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.4,
        "max_tokens": 800,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
    }
    raw = await asyncio.to_thread(_post_json, url, payload, headers)
    return raw["choices"][0]["message"]["content"].strip()


def _structured_safe_guidance(
    message: str,
    language: str,
    crop: Optional[str],
    topic: Optional[str],
    has_image: bool,
) -> str:
    q = f"{message} {crop or ''} {topic or ''}".lower()
    is_hi = language == "hi" or any("\u0900" <= ch <= "\u097f" for ch in message)

    if has_image:
        if is_hi:
            return (
                "**फ़ोटो आधारित प्रारंभिक कृषि मार्गदर्शन (निदान नहीं):**\n\n"
                "ध्यान दें: केवल फ़ोटो देखकर किसी फसल रोग या कीट का पक्का निदान नहीं किया जा सकता।\n\n"
                "**खेत में जांच के मुख्य बिंदु:**\n"
                "• देखें कि धब्बे, पीलापन या मुरझाना नई पत्तियों पर है या पुरानी पत्तियों पर।\n"
                "• पत्तियों की निचली सतह पर कीट, अंडे या सफेद/भूरे पाउडर जैसे लक्षण जांचें।\n"
                "• मिट्टी में अधिक नमी (जलभराव) या सूखेपन की स्थिति देखें।\n"
                "• प्रभावित पौधों को अलग से चिन्हित करें और तुरंत बिना पुष्टि के किसी रासायनिक दवा की मात्रा न डालें।\n\n"
                "**अगला कदम:**\n"
                "• सटीक पहचान के लिए प्रभावित पत्ती/पौधे के साथ **क्रान्ति ई-फसल कृषि सेवा केंद्र, रीवा (9009397520)** या नजदीकी **कृषि विज्ञान केंद्र (KVK)** से संपर्क करें।\n"
                "• लाइव एआई इमेज विश्लेषण सक्षम करने के लिए एडमिन `.env` में `GEMINI_API_KEY` या `OPENAI_API_KEY` कॉन्फ़िगर कर सकते हैं।"
            )
        return (
            "**Preliminary Crop Photo Guidance (Not a Definitive Diagnosis):**\n\n"
            "Important: A photograph alone cannot confirm a definitive plant disease or pest diagnosis.\n\n"
            "**What to inspect in the field:**\n"
            "• Check whether yellowing, spots, or curling appear first on older lower leaves or new upper shoots.\n"
            "• Inspect the underside of leaves for insects, webbing, larvae, or powdery/rusty fungal growth.\n"
            "• Check soil moisture—both waterlogging and drought stress can mimic disease symptoms.\n"
            "• Avoid applying any chemical spray or unverified dosage before confirming the actual cause.\n\n"
            "**Recommended Next Step:**\n"
            "• Bring a fresh sample or share details with **Kranti E Fasal Krishi Seva Kendra, Rewa (9009397520)** or a qualified agronomist / **KVK Rewa**.\n"
            "• Note: Configure `GEMINI_API_KEY` or `OPENAI_API_KEY` in the backend `.env` to enable live multimodal AI responses."
        )

    if any(k in q for k in ["seed", "बीज", "paddy", "धान", "wheat", "गेहूँ", "sow", "बुवाई"]):
        if is_hi:
            return (
                "**बीज चयन एवं बुवाई मार्गदर्शन:**\n\n"
                "• **प्रमाणित बीज चुनें:** हमेशा सीलबंद, ताज़ा बैच और विश्वसनीय स्रोत से प्रमाणित बीज लें।\n"
                "• **मौसम व क्षेत्र के अनुसार किस्म:** रीवा एवं विंध्य क्षेत्र की मिट्टी और सिंचाई सुविधा (सिंचित/असिंचित) के अनुसार अवधि वाली किस्म चुनें।\n"
                "• **अंकुरण जांच:** बुवाई से पहले छोटे हिस्से में अंकुरण प्रतिशत की जांच करना लाभदायक होता है।\n"
                "• **बीज उपचार:** बुवाई पूर्व बीज उपचार के लिए उत्पाद लेबल या कृषि विशेषज्ञ के निर्देशों का पालन करें।\n\n"
                "वर्तमान मौसमी बीज उपलब्धता के लिए **9009397520** पर व्हाट्सएप या कॉल करें।"
            )
        return (
            "**Seed Selection & Sowing Guidance:**\n\n"
            "• **Choose Certified Seed:** Always buy sealed packs with clear lot details and valid germination standards.\n"
            "• **Match Local Conditions:** Select crop duration (early/medium/late) according to Rewa soil type and irrigation availability.\n"
            "• **Seedbed Preparation:** Ensure well-levelled soil with adequate moisture at sowing time for uniform emergence.\n"
            "• **Seed Treatment:** Follow verified label guidance or local agronomist advice before sowing.\n\n"
            "Contact **Kranti E Fasal Krishi Seva Kendra (9009397520)** for current seasonal seed availability."
        )

    if any(k in q for k in ["fertilizer", "खाद", "nutrition", "पोषण", "npk", "urea", "dap", "soil", "मिट्टी"]):
        if is_hi:
            return (
                "**खाद एवं संतुलित फसल पोषण मार्गदर्शन:**\n\n"
                "• **मृदा परीक्षण (Soil Test):** उर्वरक की सही मात्रा तय करने के लिए मिट्टी की जांच सबसे विश्वसनीय आधार है।\n"
                "• **संतुलित पोषण:** नाइट्रोजन, फॉस्फोरस, पोटाश के साथ आवश्यकतानुसार जैविक खाद (गोबर खाद / वर्मीकम्पोस्ट) का उपयोग मिट्टी की उर्वरता बढ़ाता है।\n"
                "• **सही समय पर प्रयोग:** फॉस्फोरस व पोटाश प्रायः बुवाई के समय और नाइट्रोजन को फसल की अवस्था के अनुसार विभाजित मात्रा में दिया जाता है।\n"
                "• **सावधानी:** अत्यधिक उर्वरक प्रयोग से बचें और कृषि विशेषज्ञ की संस्तुति का पालन करें।"
            )
        return (
            "**Fertilizer & Balanced Crop Nutrition Guidance:**\n\n"
            "• **Base on Soil Testing:** A soil health card / soil test is the best guide for exact nutrient requirements.\n"
            "• **Integrated Nutrient Management:** Combine organic matter (compost/vermicompost) with balanced major and micronutrients for long-term soil health.\n"
            "• **Split Application:** Basal nutrients are typically applied near sowing, while nitrogen top-dressing is split across active vegetative stages.\n"
            "• **Avoid Over-Application:** Excess fertilizer increases cost and can attract sucking pests. Consult KVK or our store agronomist for your crop stage."
        )

    if any(k in q for k in ["irrigat", "सिंचाई", "water", "पानी", "weather", "मौसम", "rain", "बारिश"]):
        if is_hi:
            return (
                "**सिंचाई एवं मौसम आधारित कृषि सलाह:**\n\n"
                "• **क्रांतिक अवस्थाएं:** फसल की महत्वपूर्ण अवस्थाओं (जैसे गेहूँ में कल्ले फूटने व बाली निकलने, धान में फूल आने) पर नमी की कमी न होने दें।\n"
                "• **बारिश पूर्व सावधानी:** भारी बारिश का पूर्वानुमान हो तो छिड़काव टालें और खेत में जलभराव न होने दें।\n"
                "• **गर्मी में सिंचाई:** अधिक तापमान में सुबह या शाम हल्की सिंचाई करना सबसे सुरक्षित रहता है।\n"
                "• ऊपर दिए गए लाइव मौसम खंड में रीवा का ताज़ा मौसम पूर्वानुमान देखें।"
            )
        return (
            "**Irrigation & Weather-Smart Farming Guidance:**\n\n"
            "• **Critical Growth Stages:** Prioritize moisture during key stages (e.g., crown root initiation & grain filling in wheat; panicle initiation & flowering in paddy).\n"
            "• **Before Rain:** Pause foliar sprays when rain is forecast and keep drainage channels clear to prevent root rot.\n"
            "• **Heat Management:** Irrigate during early morning or evening hours during high heat to reduce evaporation loss.\n"
            "• Check the live Rewa Weather & Crop Alert banner on the homepage for real-time updates."
        )

    if any(k in q for k in ["pest", "disease", "कीट", "रोग", "फफूंद", "fung", "weed", "खरपतवार", "yellow", "पीला"]):
        if is_hi:
            return (
                "**फसल रोग, कीट एवं खरपतवार प्रबंधन (सुरक्षित सलाह):**\n\n"
                "• **नियमित निरीक्षण:** सप्ताह में 2 बार खेत में जाकर पत्तियों, तने और जड़ों की जांच करें।\n"
                "• **एकीकृत कीट प्रबंधन (IPM):** खेत की मेड़ें साफ रखें, फसल चक्र अपनाएं और आवश्यकता होने पर ही उपचार करें।\n"
                "• **मात्रा एवं सुरक्षा नियम:** किसी भी कीटनाशक, फफूंदनाशक या खरपतवारनाशी की मात्रा केवल उत्पाद के आधिकारिक लेबल और कृषि विशेषज्ञ की सलाह के अनुसार लें।\n"
                "• **सुरक्षा सावधानियाँ:** छिड़काव करते समय मास्क, दस्ताने पहनें, हवा की दिशा के विपरीत स्प्रे न करें और कटाई से पहले प्रतीक्षा अवधि (PHI) का पालन करें।\n\n"
                "सटीक पहचान के लिए फसल की फ़ोटो अपलोड करें या **9009397520** पर संपर्क करें।"
            )
        return (
            "**Crop Disease, Pest & Weed Management (Safety-First Guidance):**\n\n"
            "• **Regular Field Scouting:** Inspect crop leaves (top and underside), stems, and field borders twice a week for early detection.\n"
            "• **Integrated Pest Management (IPM):** Prioritize clean cultivation, crop rotation, resistant varieties, and mechanical/biological controls first.\n"
            "• **Dosage & Label Compliance:** Never guess chemical dosages. Always follow the verified product label and a qualified agricultural expert's advice.\n"
            "• **Spraying Safety:** Wear protective gloves and mask, avoid spraying in high wind or midday heat, and follow the Pre-Harvest Interval (PHI).\n\n"
            "For severe or unclear symptoms, consult **KVK Rewa** or **Kranti E Fasal Krishi Seva Kendra (9009397520)**."
        )

    if is_hi:
        return (
            "**क्रान्ति बीज एआई कृषि सहायक में आपका स्वागत है।**\n\n"
            "आप मुझसे हिंदी या अंग्रेजी में निम्न विषयों पर मार्गदर्शन ले सकते हैं:\n"
            "• **फसल जानकारी और बीज चयन** (धान, गेहूँ, दलहन, तिलहन, सब्जियाँ)\n"
            "• **खाद और मृदा पोषण** (संतुलित उर्वरक एवं जैविक विकल्प)\n"
            "• **सिंचाई और मौसम आधारित सलाह**\n"
            "• **फसल रोग, कीट और खरपतवार सुरक्षा मार्गदर्शन** (फ़ोटो अपलोड सहित)\n\n"
            "कृपया अपनी फसल का नाम, फसल की अवस्था (दिन) और समस्या का विवरण लिखें ताकि मैं बेहतर मार्गदर्शन दे सकूँ।"
        )
    return (
        "**Welcome to the KRANTI BEEJ AI Agriculture Assistant.**\n\n"
        "You can ask questions in English or Hindi about:\n"
        "• **Crop Information & Seed Selection** (Paddy, Wheat, Pulses, Mustard, Vegetables)\n"
        "• **Fertilizers & Soil Nutrition** (Balanced nutrition & organic practices)\n"
        "• **Irrigation & Weather-Based Farming Advice**\n"
        "• **Disease, Pest & Weed Management** (including crop photo upload for preliminary observation)\n\n"
        "Share your crop name, growth stage (days after sowing), and field observation for tailored guidance."
    )


async def generate_agri_response(
    message: str,
    language: str = "en",
    crop: Optional[str] = None,
    topic: Optional[str] = None,
    image_bytes: Optional[bytes] = None,
    mime_type: str = "image/jpeg",
) -> Dict[str, Any]:
    lang_label = "Hindi (हिंदी)" if language == "hi" else "English"
    prompt_parts = [f"Preferred reply language: {lang_label}."]
    if crop:
        prompt_parts.append(f"Crop: {crop}")
    if topic:
        prompt_parts.append(f"Topic: {topic}")
    if image_bytes:
        prompt_parts.append(
            "The farmer uploaded a crop photo. Provide cautious preliminary visual observations only (NOT a definitive diagnosis), suggest field checks, safety precautions, and consulting a local agricultural expert."
        )
    prompt_parts.append(f"Farmer's question: {message}")
    full_prompt = "\n".join(prompt_parts)

    provider = "guided_agronomy_mode"
    reply_text = ""

    if settings.GEMINI_API_KEY:
        try:
            reply_text = await _call_gemini(full_prompt, image_bytes, mime_type)
            provider = f"gemini:{settings.GEMINI_MODEL}"
        except Exception:
            reply_text = ""
    if not reply_text and settings.OPENAI_API_KEY:
        try:
            reply_text = await _call_openai(full_prompt, image_bytes, mime_type)
            provider = f"openai:{settings.OPENAI_MODEL}"
        except Exception:
            reply_text = ""

    if not reply_text:
        reply_text = _structured_safe_guidance(
            message=message,
            language=language,
            crop=crop,
            topic=topic,
            has_image=bool(image_bytes),
        )

    is_hi = language == "hi" or any("\u0900" <= ch <= "\u097f" for ch in message)
    return {
        "reply": reply_text,
        "provider": provider,
        "safety_notice": SAFETY_NOTICE_HI if is_hi else SAFETY_NOTICE_EN,
        "ai_api_configured": bool(settings.GEMINI_API_KEY or settings.OPENAI_API_KEY),
    }


CHEMICAL_CATEGORIES = {"pesticides", "fungicides", "herbicides", "fertilizers", "crop-nutrition"}


async def _find_verified_label_products(
    confirmed_problem: str,
    crop: Optional[str],
    confidence: str,
    expert_needed: bool,
    language: str,
) -> List[Dict[str, Any]]:
    """STRICT SAFETY GATE:
    - Never guess a pesticide or fertilizer.
    - Never recommend any chemical product if uncertain (confidence != 'high' or expert_needed).
    - Recommend a chemical product ONLY when:
        1) Product is actually available in KRANTI BEEJ DB (stock > 0, in_stock/limited, not demo)
        2) Its shopkeeper-entered approved_label_problems explicitly matches confirmed_problem
        3) Its shopkeeper-entered label_instructions is non-empty (verified label only; never invented).
    """
    if confidence != "high" or expert_needed or not confirmed_problem.strip():
        return []

    prob_low = confirmed_problem.strip().lower()
    crop_low = (crop or "").strip().lower()

    docs = await db_manager.db["products"].find(
        {
            "is_active": True,
            "is_demo": {"$ne": True},
            "availability": {"$in": ["in_stock", "limited"]},
        }
    ).to_list(300)

    matches: List[Dict[str, Any]] = []
    for d in docs:
        if int(d.get("stock", 0)) <= 0:
            continue
        cat = (d.get("category_slug") or "").lower()
        approved_targets = [t.strip().lower() for t in (d.get("approved_label_problems") or []) if t.strip()]
        label_inst = (d.get("label_instructions") or "").strip()

        # Must match an approved label target explicitly
        matched_target = next(
            (t for t in approved_targets if t in prob_low or prob_low in t),
            None,
        )
        if not matched_target:
            continue

        # Chemical / fertilizer products MUST have verified label instructions
        ptype = (d.get("product_type") or "").strip().lower()
        if (cat in CHEMICAL_CATEGORIES or ptype in {"pesticide", "fertilizer"}) and not label_inst:
            continue

        # If crop specified and product has suitable_crops, ensure compatibility
        suit_crops = [c.strip().lower() for c in (d.get("suitable_crops") or []) if c.strip()]
        if crop_low and suit_crops and "all" not in suit_crops:
            if not any(crop_low in sc or sc in crop_low for sc in suit_crops):
                continue

        price = float(d.get("price", 0))
        disc_price = d.get("discount_price")
        disc = float(d.get("discount_percent", 0))
        if disc_price is not None and float(disc_price) > 0 and price > 0 and float(disc_price) < price:
            final_price = round(float(disc_price), 2)
        elif price > 0 and disc > 0:
            final_price = round(price * (1 - disc / 100.0), 2)
        else:
            final_price = price

        why = (
            f"इस उत्पाद के आधिकारिक लेबल में '{matched_target}' के लिए उपयोग दर्ज है और यह वर्तमान में KRANTI BEEJ स्टोर में उपलब्ध है।"
            if language == "hi"
            else f"This product's verified manufacturer label explicitly lists '{matched_target}' and it is currently in stock at KRANTI BEEJ."
        )
        precautions = (d.get("safety_precautions") or "").strip() or (
            "छिड़काव के समय दस्ताने व मास्क पहनें, आधिकारिक लेबल निर्देश पढ़ें और कटाई प्रतीक्षा अवधि (PHI) का पालन करें।"
            if language == "hi"
            else "Wear protective gloves and mask, follow official product-label instructions, and observe the Pre-Harvest Interval (PHI)."
        )

        matches.append(
            {
                "id": d["_id"],
                "slug": d.get("slug", d["_id"]),
                "name_en": d.get("name_en", ""),
                "name_hi": d.get("name_hi", "") or d.get("name_en", ""),
                "brand": d.get("brand", ""),
                "category_slug": cat,
                "final_price": final_price,
                "unit": d.get("unit", ""),
                "stock": int(d.get("stock", 0)),
                "availability": d.get("availability", "in_stock"),
                "image": d.get("image", "/static/images/cat-protection.jpg"),
                "why_matches": why,
                "label_instructions": label_inst,
                "safety_precautions": precautions,
            }
        )

    return matches[:3]


def _extract_json_block(text: str) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                return None
    return None


async def analyze_crop_photo(
    message: str,
    language: str,
    crop: Optional[str],
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
) -> Dict[str, Any]:
    """Structured action-oriented crop photo analysis with strict chemical safety guardrails."""
    is_hi = language == "hi" or any("\u0900" <= ch <= "\u097f" for ch in message)
    lang_code = "hi" if is_hi else "en"
    lang_name = "simple Hindi (सरल हिंदी)" if is_hi else "simple English"

    # Default safe structure (used when no vision API key is configured or parsing fails)
    possible_problem = (
        "फ़ोटो के आधार पर सटीक रोग या कीट की पुष्टि बिना लाइव एआई विज़न या प्रत्यक्ष खेत जांच के नहीं की जा सकती। "
        "पत्तियों पर पीलापन, धब्बे या मुरझाना पोषक तत्व की कमी, पानी के तनाव (कम/अधिक नमी), कीट या फफूंद के कारण हो सकता है।"
        if is_hi
        else "A single photo without verified expert inspection cannot confirm the exact cause. "
        "Visible leaf spots, yellowing, or wilting may be caused by nutrient imbalance, water/drainage stress, pests, or fungal infection."
    )
    problem_keyword = ""
    confidence = "low"
    expert_needed = True
    next_steps = (
        [
            "प्रभावित पत्तियों की निचली सतह और तने पर कीट, अंडे या सफेद/भूरे धब्बे ध्यान से देखें।",
            "खेत में मिट्टी की नमी जांचें—जलभराव या अधिक सूखापन भी रोग जैसे लक्षण दिखाता है।",
            "बिना पुष्टि के किसी कीटनाशक, फफूंदनाशक या खाद का छिड़काव न करें।",
            "ताज़ी प्रभावित पत्ती या पौधे का नमूना लेकर KRANTI BEEJ (रीवा) या नजदीकी कृषि विशेषज्ञ / KVK रीवा से पुष्टि करवाएं।",
        ]
        if is_hi
        else [
            "Inspect the underside of affected leaves and stems for insects, larvae, or powdery/dark spots.",
            "Check soil moisture and field drainage—waterlogging or drought stress often mimics disease.",
            "Do NOT apply any unverified chemical pesticide or fertilizer before confirming the cause.",
            "Share a clear close-up photo with KRANTI BEEJ (9009397520) or bring a fresh plant sample to an agricultural expert / KVK Rewa.",
        ]
    )
    provider = "safe_visual_triage_mode"

    # If live multimodal AI API key is configured on backend, request structured JSON observation
    if settings.GEMINI_API_KEY or settings.OPENAI_API_KEY:
        vision_prompt = (
            f"Analyze this farmer's crop photo carefully and respond ONLY as valid JSON (no markdown fences) in {lang_name}.\n"
            f"Crop mentioned: {crop or 'Not specified'}. Farmer note: {message}\n"
            "STRICT RULES:\n"
            "- Never invent chemical product names, dosages, or application rates.\n"
            "- Be honest about uncertainty. Set confidence to 'low', 'medium', or 'high'.\n"
            "- Set expert_confirmation_needed to true unless the symptom is unmistakable AND non-hazardous.\n"
            "Return JSON with exact keys:\n"
            "{\n"
            '  "possible_problem": "short clear description in requested language",\n'
            '  "problem_keyword_en": "short 1-3 word English problem name e.g. Leaf Blight, Aphids, Powdery Mildew, or Unknown",\n'
            '  "confidence": "low" | "medium" | "high",\n'
            '  "next_steps": ["step 1", "step 2", "step 3"],\n'
            '  "expert_confirmation_needed": true | false\n'
            "}"
        )
        try:
            raw_txt = (
                await _call_gemini(vision_prompt, image_bytes, mime_type)
                if settings.GEMINI_API_KEY
                else await _call_openai(vision_prompt, image_bytes, mime_type)
            )
            parsed = _extract_json_block(raw_txt)
            if parsed and parsed.get("possible_problem"):
                possible_problem = str(parsed["possible_problem"]).strip()
                problem_keyword = str(parsed.get("problem_keyword_en", "")).strip()
                c_val = str(parsed.get("confidence", "low")).strip().lower()
                confidence = c_val if c_val in {"low", "medium", "high"} else "low"
                if isinstance(parsed.get("next_steps"), list) and parsed["next_steps"]:
                    next_steps = [str(s).strip() for s in parsed["next_steps"][:5] if str(s).strip()]
                expert_needed = bool(parsed.get("expert_confirmation_needed", True))
                if confidence != "high":
                    expert_needed = True
                provider = f"gemini:{settings.GEMINI_MODEL}" if settings.GEMINI_API_KEY else f"openai:{settings.OPENAI_MODEL}"
        except Exception:
            pass

    conf_labels = {
        "low": ("कम विश्वास (विशेषज्ञ जांच आवश्यक)" if is_hi else "Low Confidence (Expert Verification Needed)"),
        "medium": ("मध्यम विश्वास (पुष्टि आवश्यक)" if is_hi else "Medium Confidence (Confirmation Recommended)"),
        "high": ("उच्च विश्वास" if is_hi else "High Confidence"),
    }

    expert_advice = (
        (
            "हाँ — किसी भी रासायनिक दवा के उपयोग से पहले कृषि विशेषज्ञ, केवीके रीवा या क्रान्ति ई-फसल कृषि सेवा केंद्र (9009397520) से पुष्टि अवश्य करवाएं।"
            if is_hi
            else "Yes — Please have a qualified agricultural expert, KVK Rewa, or Kranti E Fasal Krishi Seva Kendra (9009397520) confirm the diagnosis before using any chemical treatment."
        )
        if expert_needed
        else (
            "प्रारंभिक पहचान स्पष्ट है, फिर भी छिड़काव से पहले उत्पाद लेबल और आवश्यकता होने पर कृषि विशेषज्ञ की सलाह लें।"
            if is_hi
            else "Preliminary identification is clear, though you should still verify the product label and consult an agronomist if symptoms spread."
        )
    )

    # STRICT verified-label product matching (returns [] whenever uncertain or no approved label match!)
    matched_products = await _find_verified_label_products(
        confirmed_problem=problem_keyword,
        crop=crop,
        confidence=confidence,
        expert_needed=expert_needed,
        language=lang_code,
    )

    no_chemical_note = (
        "चूँकि इस फ़ोटो से निश्चित पुष्टि नहीं हुई है या कोई सत्यापित-लेबल मिलान उपलब्ध नहीं है, इसलिए कोई रासायनिक कीटनाशक या खाद नहीं सुझाया गया है। कृपया नीचे दिए गए व्हाट्सएप बटन से दुकानदार / विशेषज्ञ से सलाह लें।"
        if is_hi
        else "No chemical pesticide or fertilizer is recommended because either the identification is not certain or no approved product-label match is currently in store stock. Please ask the shopkeeper on WhatsApp below for verified guidance."
    )

    wa_msg = (
        f"Namaste KRANTI BEEJ,\n"
        f"I uploaded a crop photo on your website for help.\n"
        f"Crop: {crop or 'Not specified'}\n"
        f"Farmer Note: {message}\n"
        f"AI Observation ({confidence} confidence): {possible_problem[:180]}\n"
        f"Please verify and guide me on the right next step."
    )
    shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
    wa_url = build_click_to_chat_url(shop.get("whatsapp_number", "919009397520"), wa_msg)

    return {
        "possible_problem": possible_problem,
        "confidence": confidence,
        "confidence_label": conf_labels[confidence],
        "next_steps": next_steps,
        "expert_confirmation_needed": expert_needed,
        "expert_advice": expert_advice,
        "matched_products": matched_products,
        "no_product_reason": "" if matched_products else no_chemical_note,
        "whatsapp_url": wa_url,
        "safety_notice": SAFETY_NOTICE_HI if is_hi else SAFETY_NOTICE_EN,
        "provider": provider,
        "ai_api_configured": bool(settings.GEMINI_API_KEY or settings.OPENAI_API_KEY),
    }
