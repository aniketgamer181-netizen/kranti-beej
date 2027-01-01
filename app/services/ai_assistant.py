"""AI Agriculture Assistant service (backend-only API integration with strict safety guardrails)."""
import asyncio
import base64
import json
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from app.config import settings
from app.database import db_manager
from app.services.whatsapp import build_click_to_chat_url


class AIProviderError(Exception):
    """Raised when the live AI API key is missing, invalid, or the provider request fails."""
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code

SYSTEM_SAFETY_PROMPT = """You are the AI Agriculture Assistant for KRANTI BEEJ (क्रान्ति बीज — Kranti E Fasal Krishi Seva Kendra, District Rewa, Madhya Pradesh, India).
You help Indian farmers in clear, respectful, practical Hindi or English.

CONVERSATION & LANGUAGE RULES:
1. ALWAYS match the farmer's language: if the farmer writes in Hindi (Devanagari) OR Hinglish (Romanized Hindi like "gehu ki sinchai kab karein") OR asks to speak in Hindi, ALWAYS reply in clear, simple Hindi. If they write in English, reply in clear English.
2. NEVER repeat a generic "Welcome to KRANTI BEEJ" greeting or menu list after the conversation has started. Answer the farmer's actual question directly right away.
3. Maintain full context from the previous conversation turns for follow-up questions.
4. Understand short queries and variety/product numbers (e.g., "1650 गेहूँ"). If a variety or product code like "1650 गेहूँ" is ambiguous or unverified, politely ask whether the farmer means a specific wheat variety (गेहूँ की किस्म) or a commercial seed product, and NEVER invent unverified variety specifications, yield claims, or fake product facts.

STRICT MANDATORY SAFETY RULES:
1. NEVER make a definitive disease or pest diagnosis from an uploaded photo or short text alone. Frame feedback as preliminary possibilities to verify in the field.
2. NEVER recommend specific chemical pesticide, fungicide, or herbicide dosages (ml/litre, g/acre) unless explicitly stating that the farmer MUST follow the verified manufacturer product label and local agricultural officer's recommendation.
3. NEVER invent pesticide brand names, fake product names, or guaranteed yield/cure claims.
4. Always prioritize Integrated Pest Management (IPM), soil testing, certified seed selection, proper irrigation, and preventive agronomy first.
5. Whenever chemical crop protection might be considered, include safety precautions (gloves, mask, avoiding spraying in strong wind/rain/midday heat, respecting Pre-Harvest Interval).
6. For severe crop damage or uncertain symptoms, recommend consulting a qualified local agricultural expert, Krishi Vigyan Kendra (KVK Rewa), or visiting Kranti E Fasal Krishi Seva Kendra (9009397520).
7. Keep answers direct, concise, structured with bullet points, and easy for Indian farmers to read.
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


async def _call_gemini(
    prompt: str,
    image_bytes: Optional[bytes] = None,
    mime_type: str = "image/jpeg",
    history: Optional[List[Dict[str, str]]] = None,
) -> str:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
    )
    contents: List[Dict[str, Any]] = []
    for turn in (history or [])[-8:]:
        g_role = "model" if turn.get("role") == "assistant" else "user"
        txt = (turn.get("content") or "").strip()
        if txt:
            contents.append({"role": g_role, "parts": [{"text": txt}]})

    parts: List[Dict[str, Any]] = [{"text": prompt}]
    if image_bytes:
        parts.append(
            {
                "inline_data": {
                    "mime_type": mime_type,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            }
        )
    contents.append({"role": "user", "parts": parts})
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_SAFETY_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.35, "maxOutputTokens": 700},
    }
    raw = await asyncio.to_thread(
        _post_json, url, payload, {"Content-Type": "application/json"}
    )
    candidates = raw.get("candidates") or []
    if not candidates:
        raise RuntimeError("Empty AI response")
    out_parts = candidates[0].get("content", {}).get("parts") or []
    return "\n".join(p.get("text", "") for p in out_parts).strip()


async def _call_openai(
    prompt: str,
    image_bytes: Optional[bytes] = None,
    mime_type: str = "image/jpeg",
    history: Optional[List[Dict[str, str]]] = None,
) -> str:
    url = "https://api.openai.com/v1/chat/completions"
    messages: List[Dict[str, Any]] = [{"role": "system", "content": SYSTEM_SAFETY_PROMPT}]
    for turn in (history or [])[-8:]:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        txt = (turn.get("content") or "").strip()
        if txt:
            messages.append({"role": role, "content": txt})

    user_content: Any = prompt
    if image_bytes:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        user_content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
        ]
    messages.append({"role": "user", "content": user_content})
    payload = {
        "model": settings.OPENAI_MODEL,
        "messages": messages,
        "temperature": 0.35,
        "max_tokens": 700,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
    }
    raw = await asyncio.to_thread(_post_json, url, payload, headers)
    return raw["choices"][0]["message"]["content"].strip()


HINGLISH_MARKERS = {
    "gehu", "gehun", "dhan", "khad", "sinchai", "fasal", "patte", "peele", "pila",
    "kheti", "beej", "kab", "kaise", "kaun", "batao", "bataiye", "bare", "kitna",
    "kya", "meri", "mera", "mein", "hain", "karein", "dalen", "daalen", "rog",
    "keet", "dawa", "pani", "paani", "buwai", "hindi", "namaste",
}


def detect_language(message: str, requested_lang: str = "auto", history: Optional[List[Dict[str, str]]] = None) -> str:
    """Detect Hindi, English, or Hinglish accurately. Hindi/Hinglish -> 'hi'."""
    msg = (message or "").strip()
    low = msg.lower()
    if any("\u0900" <= ch <= "\u097f" for ch in msg):
        return "hi"
    if re.search(r"\b(hindi|hinglish|हिंदी|हिन्दी)\b", low):
        return "hi"
    if re.search(r"\b(english|अंग्रेजी)\b", low) and len(msg.split()) <= 5:
        return "en"
    tokens = set(re.findall(r"[a-zA-Z]+", low))
    if len(tokens & HINGLISH_MARKERS) >= 1:
        return "hi"
    if requested_lang == "hi":
        return "hi"
    if history:
        last_user = next((t.get("content", "") for t in reversed(history) if t.get("role") == "user"), "")
        if any("\u0900" <= ch <= "\u097f" for ch in last_user):
            return "hi"
    return "en"


def _is_language_switch_only(message: str) -> Optional[str]:
    low = re.sub(r"[^\w\s\u0900-\u097f]", "", (message or "").strip().lower())
    if low in {"hindi", "hindi me", "hindi mein", "in hindi", "हिंदी", "हिन्दी", "हिंदी में"}:
        return "hi"
    if low in {"english", "in english", "english me", "अंग्रेजी", "अंग्रेजी में"}:
        return "en"
    return None


def _structured_safe_guidance(
    message: str,
    language: str,
    crop: Optional[str],
    topic: Optional[str],
    has_image: bool,
) -> str:
    q = f"{message} {crop or ''} {topic or ''}".lower()
    is_hi = language == "hi"

    # Ambiguous numbered wheat/crop variety or seed product query (e.g., "1650 गेहूँ")
    num_match = re.search(r"\b(\d{3,4})\b", message or "")
    if num_match and any(k in q for k in ["गेहूँ", "गेहूं", "wheat", "gehu", "gehun", "धान", "paddy", "बीज", "seed"]):
        code = num_match.group(1)
        if is_hi:
            return (
                f"**{code} गेहूँ / बीज के बारे में स्पष्टीकरण:**\n\n"
                f"कृपया स्पष्ट करें कि आप **'{code}'** से क्या जानना चाहते हैं:\n"
                f"1. **क्या यह किसी गेहूँ की किस्म (Wheat Variety)** का नंबर है (जैसे HI {code} / GW {code} / HD सीरीज)?\n"
                f"2. **या यह किसी कंपनी के बीज उत्पाद/पैक** का नाम या कोड है?\n\n"
                f"• हम बिना सत्यापित कृषि स्रोत के किसी किस्म की उपज या अवधि का अनुमान नहीं लगाते।\n"
                f"• यदि आप पूरा किस्म नाम या ब्रांड बताएँ (या पैक की फ़ोटो भेजें), तो मैं सटीक जानकारी दे सकूँगा। रीवा में उपलब्ध बीज किस्मों के लिए **9009397520** पर व्हाट्सएप भी कर सकते हैं।"
            )
        return (
            f"**Clarification about {code} Wheat / Seed:**\n\n"
            f"Could you clarify what you mean by **'{code}'**:\n"
            f"1. A **wheat variety code** (e.g., HI {code} / GW {code} / HD series)?\n"
            f"2. Or a **specific commercial seed product / pack**?\n\n"
            f"• We do not invent unverified variety yield or duration figures.\n"
            f"• Share the full variety name or seed brand for verified guidance, or contact **Kranti E Fasal Krishi Seva Kendra (9009397520)** for current Rewa store stock."
        )

    if any(k in q for k in ["पीला", "पीले", "yellow", "पत्ते", "पत्ती", "leaf", "pest", "disease", "कीट", "रोग", "फफूंद", "fung", "weed", "खरपतवार", "मुरझा"]):
        if is_hi:
            return (
                "**फसल में पत्ते पीले होने / रोग के संभावित कारण और अगला कदम:**\n\n"
                "• **पोषक तत्व की कमी:** नाइट्रोजन (पुरानी निचली पत्तियों पर पीलापन), ज़िंक या आयरन (नई ऊपरी पत्तियों पर पीलापन) की कमी से पत्ते पीले पड़ सकते हैं।\n"
                "• **पानी का तनाव:** खेत में अधिक जलभराव (जड़ों में हवा की कमी) या लंबे सूखेपन से भी पत्तियाँ पीली होती हैं।\n"
                "• **कीट या फफूंद रोग:** पत्तियों की निचली सतह पर रस चूसने वाले कीट, धब्बे या फफूंद की जांच करें।\n\n"
                "**क्या करें:**\n"
                "• सबसे पहले अपनी फसल का नाम, बुवाई के दिन और यह बताएं कि पीलापन नई पत्तियों पर है या पुरानी पत्तियों पर।\n"
                "• बिना सही कारण की पुष्टि के किसी रासायनिक दवा की मात्रा न डालें। सटीक जांच के लिए फ़ोटो अपलोड करें या **9009397520** / केवीके रीवा से सलाह लें।"
            )
        return (
            "**Possible Causes of Yellowing Leaves & Next Steps:**\n\n"
            "• **Nutrient Deficiency:** Older lower leaves turning yellow often points toward nitrogen deficiency; younger upper leaves turning yellow can relate to iron, zinc, or sulphur imbalance.\n"
            "• **Water Stress:** Both waterlogging (poor root aeration) and drought stress cause leaf yellowing.\n"
            "• **Pests or Fungal Spots:** Inspect leaf undersides for sucking pests, insects, or spots.\n\n"
            "**What to do next:**\n"
            "• Tell me your crop name, days after sowing, and whether yellowing is on older or newer leaves.\n"
            "• Avoid unverified chemical sprays before confirming the cause. Upload a clear crop photo or contact **9009397520** / KVK Rewa."
        )

    if any(k in q for k in ["irrigat", "सिंचाई", "water", "पानी", "weather", "मौसम", "rain", "बारिश", "sinchai"]):
        if is_hi:
            return (
                "**गेहूँ / फसल सिंचाई की सही अवस्थाएं:**\n\n"
                "• **पहली सिंचाई (सबसे महत्वपूर्ण — CRI अवस्था):** गेहूँ में बुवाई के **20 से 25 दिन बाद** (ताज मूल अवस्था) पहली सिंचाई अवश्य करें।\n"
                "• **दूसरी सिंचाई:** बुवाई के **40–45 दिन बाद** (कल्ले फूटने की अवस्था)।\n"
                "• **तीसरी व चौथी सिंचाई:** **60–65 दिन** (गाँठ बनने) और **80–85 दिन** (फूल/बाली निकलने की अवस्था)।\n"
                "• **पाँचवीं सिंचाई:** **100–105 दिन** (दूधिया/दाना भरने की अवस्था)।\n"
                "• मिट्टी के प्रकार (भारी/हल्की) और बारिश के अनुसार अंतर थोड़ा बदल सकता है।"
            )
        return (
            "**Wheat & Crop Irrigation Schedule:**\n\n"
            "• **1st Irrigation (Most Critical — CRI Stage):** **20–25 days after sowing** (Crown Root Initiation).\n"
            "• **2nd Irrigation:** **40–45 days** (Active tillering stage).\n"
            "• **3rd & 4th Irrigations:** **60–65 days** (Jointing) and **80–85 days** (Flowering / heading).\n"
            "• **5th Irrigation:** **100–105 days** (Milking / grain filling stage).\n"
            "• Adjust timing slightly based on soil moisture, soil type, and local rainfall."
        )

    if any(k in q for k in ["fertilizer", "खाद", "khad", "nutrition", "पोषण", "npk", "urea", "dap", "यूरिया", "डीएपी", "soil", "मिट्टी"]):
        if is_hi:
            return (
                "**गेहूँ व फसल में संतुलित खाद प्रबंधन:**\n\n"
                "• **मृदा परीक्षण (Soil Health Card):** खाद की सही मात्रा मिट्टी जांच के आधार पर तय करना सबसे सुरक्षित और लाभकारी है।\n"
                "• **बुवाई के समय (आधार खाद):** फॉस्फोरस (जैसे DAP/SSP) और पोटाश (MOP) की पूरी मात्रा तथा नाइट्रोजन का एक हिस्सा बुवाई के समय दिया जाता है।\n"
                "• **टॉप ड्रेसिंग (ऊपरी खाद):** शेष नाइट्रोजन (यूरिया) को पहली सिंचाई (20–25 दिन) और कल्ले फूटने की अवस्था में विभाजित करके दें।\n"
                "• **जैविक व सूक्ष्म पोषण:** गोबर खाद/वर्मीकम्पोस्ट और मिट्टी जांच में कमी होने पर ज़िंक/सल्फर का उपयोग करें। अपनी फसल व क्षेत्रफल बताएं तो और सटीक मार्गदर्शन दे सकता हूँ।"
            )
        return (
            "**Balanced Fertilizer Guidance for Wheat & Field Crops:**\n\n"
            "• **Follow Soil Testing:** Base exact fertilizer quantities on a Soil Health Card / soil test.\n"
            "• **Basal Application (At Sowing):** Full Phosphorus & Potash along with part of Nitrogen is generally applied at sowing.\n"
            "• **Top Dressing:** Split remaining Nitrogen (e.g., Urea) around the first irrigation (20–25 DAS) and tillering stage.\n"
            "• **Organic & Micronutrients:** Incorporate compost/vermicompost and apply Zinc/Sulphur only if soil tests or symptoms indicate deficiency."
        )

    if any(k in q for k in ["seed", "बीज", "paddy", "धान", "wheat", "गेहूँ", "गेहूं", "sow", "बुवाई"]):
        if is_hi:
            return (
                "**बीज चयन एवं बुवाई मार्गदर्शन:**\n\n"
                "• **प्रमाणित बीज चुनें:** हमेशा सीलबंद, ताज़ा बैच और विश्वसनीय स्रोत से प्रमाणित बीज लें।\n"
                "• **क्षेत्र व सिंचाई के अनुसार किस्म:** रीवा एवं मध्य प्रदेश की मिट्टी और सिंचाई सुविधा (सिंचित/असिंचित) के अनुसार समय से बुवाई या पछेती किस्म चुनें।\n"
                "• **बीज उपचार:** बुवाई पूर्व बीज उपचार के लिए उत्पाद लेबल या कृषि विशेषज्ञ के निर्देशों का पालन करें।\n\n"
                "यदि आप किसी विशेष किस्म का नाम पूछ रहे हैं, तो कृपया उसका पूरा नाम लिखें। वर्तमान स्टॉक के लिए **9009397520** पर संपर्क करें।"
            )
        return (
            "**Seed Selection & Sowing Guidance:**\n\n"
            "• **Choose Certified Seed:** Always buy sealed packs with clear lot details and verified germination standards.\n"
            "• **Match Local Conditions:** Select timely-sown or late-sown varieties suited to Rewa soil and irrigation availability.\n"
            "• **Seed Treatment:** Follow official label instructions or local agronomist advice before sowing.\n\n"
            "Share the full variety name if you want specific guidance, or contact **9009397520** for store availability."
        )

    if is_hi:
        return (
            "कृपया अपनी फसल का नाम (जैसे गेहूँ, धान, चना, सरसों या सब्जी) और अपनी मुख्य समस्या या सवाल (सिंचाई, खाद, बीज किस्म या पत्ती का लक्षण) थोड़ा स्पष्ट लिखें ताकि मैं सीधे सटीक उत्तर दे सकूँ।"
        )
    return (
        "Please share your crop name (e.g., Wheat, Paddy, Gram, Mustard, Vegetables) and your specific question (irrigation, fertilizer, variety, or crop symptom) so I can give you a direct answer."
    )


async def generate_agri_response(
    message: str,
    language: str = "auto",
    crop: Optional[str] = None,
    topic: Optional[str] = None,
    image_bytes: Optional[bytes] = None,
    mime_type: str = "image/jpeg",
    history: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    # 1. Handle explicit language switch request cleanly without repeating welcome message
    switch_to = _is_language_switch_only(message)
    if switch_to == "hi":
        return {
            "reply": "जी बिल्कुल! अब मैं आपके सभी कृषि प्रश्नों का उत्तर सरल हिंदी में दूँगा। कृपया अपनी फसल (जैसे गेहूँ, धान, चना, सरसों) या खेती से जुड़ा प्रश्न पूछें।",
            "detected_language": "hi",
            "provider": "language_switch",
            "safety_notice": SAFETY_NOTICE_HI,
            "ai_api_configured": bool(settings.GEMINI_API_KEY or settings.OPENAI_API_KEY),
        }
    if switch_to == "en":
        return {
            "reply": "Sure! I will reply in clear English. Please ask your question about crops, seeds, irrigation, fertilizers, or plant care.",
            "detected_language": "en",
            "provider": "language_switch",
            "safety_notice": SAFETY_NOTICE_EN,
            "ai_api_configured": bool(settings.GEMINI_API_KEY or settings.OPENAI_API_KEY),
        }

    # 2. Detect actual language (Hindi / Hinglish / English)
    resolved_lang = detect_language(message, requested_lang=language, history=history)
    is_hi = resolved_lang == "hi"
    lang_label = "simple Hindi (सरल हिंदी — देवनागरी लिपि में)" if is_hi else "clear English"

    # 3. Check if a specific numeric code (like "1650") matches any real KRANTI BEEJ store product
    store_context = ""
    num_match = re.search(r"\b(\d{3,4})\b", message or "")
    if num_match:
        code = num_match.group(1)
        try:
            matched_prods = await db_manager.db["products"].find(
                {
                    "is_active": True,
                    "is_demo": {"$ne": True},
                    "$or": [
                        {"name_en": {"$regex": code, "$options": "i"}},
                        {"name_hi": {"$regex": code, "$options": "i"}},
                        {"brand": {"$regex": code, "$options": "i"}},
                    ],
                }
            ).to_list(3)
            if matched_prods:
                names = ", ".join(p.get("name_en", "") for p in matched_prods)
                store_context = f"\nNote: Matching KRANTI BEEJ store product(s) found for '{code}': {names}."
            else:
                store_context = (
                    f"\nNote: No store product matching '{code}' is currently listed in KRANTI BEEJ inventory. "
                    f"If '{code}' is ambiguous (e.g., '{code} गेहूँ'), ask whether the user means a wheat variety or a seed product, "
                    f"and do not invent unverified variety statistics."
                )
        except Exception:
            pass

    prompt_parts = [
        f"Reply STRICTLY in {lang_label}. Do NOT repeat a welcome message or menu list; answer the farmer's question directly."
    ]
    if crop:
        prompt_parts.append(f"Selected Crop: {crop}")
    if topic:
        prompt_parts.append(f"Topic: {topic}")
    if store_context:
        prompt_parts.append(store_context)
    prompt_parts.append(f"Farmer's message: {message}")
    full_prompt = "\n".join(prompt_parts)

    provider = ""
    reply_text = ""
    errors: List[str] = []

    if not settings.GEMINI_API_KEY and not settings.OPENAI_API_KEY:
        msg = (
            "एआई API Key सर्वर पर कॉन्फ़िगर नहीं है। कृपया बैकएंड एनवायरनमेंट वेरिएबल (.env / Render Environment) में GEMINI_API_KEY या OPENAI_API_KEY सेट करें।"
            if is_hi
            else "AI API key is not configured on the server. Please set GEMINI_API_KEY or OPENAI_API_KEY in backend environment variables (.env / Render Environment)."
        )
        raise AIProviderError(msg, status_code=503)

    if settings.GEMINI_API_KEY:
        try:
            reply_text = await _call_gemini(full_prompt, image_bytes, mime_type, history=history)
            provider = f"gemini:{settings.GEMINI_MODEL}"
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", "ignore")[:180]
            if exc.code in (400, 401, 403):
                errors.append(f"Gemini API key invalid or unauthorized (HTTP {exc.code})")
            elif exc.code == 429:
                errors.append("Gemini API rate limit / quota exceeded (HTTP 429)")
            else:
                errors.append(f"Gemini API error (HTTP {exc.code}): {err_body}")
        except Exception as exc:
            errors.append(f"Gemini API unreachable ({type(exc).__name__})")

    if not reply_text and settings.OPENAI_API_KEY:
        try:
            reply_text = await _call_openai(full_prompt, image_bytes, mime_type, history=history)
            provider = f"openai:{settings.OPENAI_MODEL}"
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                errors.append(f"OpenAI API key invalid or unauthorized (HTTP {exc.code})")
            elif exc.code == 429:
                errors.append("OpenAI API quota / credits exhausted (HTTP 429)")
            else:
                errors.append(f"OpenAI API error (HTTP {exc.code})")
        except Exception as exc:
            errors.append(f"OpenAI API unreachable ({type(exc).__name__})")

    if not reply_text:
        detail_str = "; ".join(errors) if errors else "AI provider did not return a response."
        msg = (
            f"लाइव एआई सेवा अभी उपलब्ध नहीं है। कारण: {detail_str}। कृपया बैकएंड में वैध AI API Key जांचें।"
            if is_hi
            else f"Live AI service is currently unavailable. Reason: {detail_str}. Please verify your backend AI API key."
        )
        raise AIProviderError(msg, status_code=502)

    return {
        "reply": reply_text,
        "detected_language": resolved_lang,
        "provider": provider,
        "safety_notice": SAFETY_NOTICE_HI if is_hi else SAFETY_NOTICE_EN,
        "ai_api_configured": True,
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
