"""Configuration management for KRANTI BEEJ backend."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8000
    SITE_URL: str = "http://127.0.0.1:8000"

    # Security — loaded from environment (.env), never hardcoded
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    # Admin bootstrap credentials (env-driven)
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""
    ADMIN_NAME: str = "Sachin Singh"

    # MongoDB / MongoDB Atlas
    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "kranti_beej"
    # Never silently fall back to local JSON in production (APP_ENV=production always forbids fallback)
    ALLOW_LOCAL_JSON_FALLBACK: bool = True

    # Weather (District Rewa, Madhya Pradesh default)
    WEATHER_LOCATION_NAME: str = "Rewa, Madhya Pradesh"
    WEATHER_LAT: float = 24.5362
    WEATHER_LON: float = 81.3037
    OPENWEATHER_API_KEY: str = ""

    # AI API (backend-only)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-flash-lite-latest"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    # Official WhatsApp Business Cloud API (Optional — falls back to click-to-chat)
    WHATSAPP_API_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_SHOPKEEPER_NUMBER: str = ""

    # SEO / Google Search Console
    GOOGLE_SITE_VERIFICATION: str = ""

    # Admin Recovery Key & Automated Backup Schedule
    ADMIN_RECOVERY_KEY: str = ""
    BACKUP_INTERVAL_HOURS: int = 24

    # Transactional Email (SMTP) for Customer Password Reset
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_USE_TLS: bool = True

    # Upload limits
    MAX_UPLOAD_MB: int = 5


settings = Settings()
