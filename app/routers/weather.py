"""Live weather route."""
from fastapi import APIRouter

from app.config import settings
from app.database import db_manager
from app.services.weather import fetch_live_weather

router = APIRouter(prefix="/api", tags=["weather"])


@router.get("/weather")
async def get_weather():
    shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
    lat = float(shop.get("weather_lat", settings.WEATHER_LAT))
    lon = float(shop.get("weather_lon", settings.WEATHER_LON))
    loc = shop.get("weather_location_name") or settings.WEATHER_LOCATION_NAME
    return await fetch_live_weather(lat=lat, lon=lon, location_name=loc)
