# KRANTI BEEJ (क्रान्ति बीज) — Agriculture E-Commerce Platform

**Business:** Kranti E Fasal Krishi Seva Kendra  
**Proprietor:** Sachin Singh  
**Contact / WhatsApp:** 9009397520  
**Address:** बीड़ा सेमरिया रोड, जे.जे. कॉन्वेंट स्कूल के बगल में, जिला रीवा, मध्य प्रदेश।

## Features Implemented

- **Editorial Bilingual Storefront (English & हिंदी):** Warm cream, white, forest green, and harvest gold design system with bespoke agricultural photography.
- **16 Customer Pages:** Home, Shop/All Products, Product Details, Product Categories, Shopping Cart, Checkout (Order Request), Order Tracking, My Account, Login & Registration, Crop Solutions, AI Agriculture Assistant, About Us, Contact Us, Privacy Policy, Terms & Conditions, Return & Refund Policy.
- **10 Agricultural Categories:** Seeds (बीज), Paddy Seeds (धान), Wheat Seeds (गेहूँ), Fertilizers (खाद), Pesticides (कीटनाशक), Fungicides (फफूंदनाशक), Herbicides (खरपतवार नियंत्रण), Organic Products (जैविक उत्पाद), Crop Nutrition (फसल पोषण), Agricultural Equipment (कृषि उपकरण).
- **Transparent Demo Inventory & Order Requests:** Seeded products are clearly labelled as Demo Items until updated in the Admin Dashboard. Orders are submitted as requests pending shopkeeper acceptance—no unauthorized payment gateways.
- **Separate Secure Admin Dashboard (`/admin`):** Role-based JWT authentication, overview & sales reports, product CRUD + safe image upload, category management, order accept/reject/status updates, offers, banners, customer list, enquiries, and live shop information settings.
- **AI Agriculture Assistant (`/ai-assistant`):** Backend-only Gemini / OpenAI integration (zero keys in frontend JS) with Hindi/English Q&A, crop photo upload, and strict agricultural safety guardrails.
- **Live Weather & Crop Alerts:** Genuine Open-Meteo (or optional OpenWeatherMap) integration for configurable coordinates (default: District Rewa, Madhya Pradesh).
- **SEO & Structured Data:** Clean URLs, meta descriptions, Open Graph tags, `LocalBusiness` JSON-LD, `/robots.txt`, and `/sitemap.xml`.

## Running Locally

1. Copy `.env.example` to `.env` and configure `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `MONGODB_URI`, and optional `GEMINI_API_KEY` / `OPENAI_API_KEY`.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Start the server:
   ```bash
   python run.py
   ```
4. Open `http://127.0.0.1:8000` (Storefront) and `http://127.0.0.1:8000/admin` (Admin Dashboard).

> **Database Note:** Connects to MongoDB via `MONGODB_URI` (`motor`). If MongoDB is not running locally, the server automatically falls back to a persistent local JSON store (`data/local_db.json`) and switches to MongoDB as soon as `mongod` is available.
