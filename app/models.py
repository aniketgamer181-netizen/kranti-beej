"""Pydantic data models for KRANTI BEEJ."""
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field, model_validator


# --- Auth ---
class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    phone: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=6, max_length=128)
    address: str = Field(default="", max_length=300)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    phone: Optional[str] = Field(None, min_length=10, max_length=15)
    address: Optional[str] = Field(None, max_length=300)


# --- Categories ---
class CategoryCreate(BaseModel):
    name_en: str = Field(..., min_length=2, max_length=80)
    name_hi: str = Field(..., min_length=1, max_length=80)
    slug: str = Field(..., min_length=2, max_length=80)
    description_en: str = Field(default="", max_length=400)
    description_hi: str = Field(default="", max_length=400)
    image: str = Field(default="/static/images/cat-seeds.jpg")
    display_order: int = Field(default=0)
    is_active: bool = Field(default=True)


class CategoryUpdate(BaseModel):
    name_en: Optional[str] = None
    name_hi: Optional[str] = None
    description_en: Optional[str] = None
    description_hi: Optional[str] = None
    image: Optional[str] = None
    display_order: Optional[int] = None
    is_active: Optional[bool] = None


# --- Products ---
class ProductCreate(BaseModel):
    name_en: str = Field(..., min_length=2, max_length=160)
    name_hi: str = Field(default="", max_length=160)
    slug: Optional[str] = None
    category_slug: str = Field(..., min_length=2, max_length=80)
    brand: str = Field(..., min_length=1, max_length=100)
    price: float = Field(..., ge=0)
    discount_price: Optional[float] = Field(default=None, ge=0)
    discount_percent: float = Field(default=0, ge=0, le=90)
    product_type: Literal["Seed", "Fertilizer", "Pesticide", "Other"] = Field(default="Seed")
    unit: str = Field(default="1 Pack", max_length=40)
    stock: int = Field(default=0, ge=0)
    min_stock_level: int = Field(default=5, ge=0)
    availability: str = Field(default="in_stock")  # in_stock | limited | out_of_stock | enquiry_only
    image: str = Field(default="/static/images/cat-seeds.jpg")
    gallery: List[str] = Field(default_factory=list)
    description_en: str = Field(default="", max_length=2000)
    description_hi: str = Field(default="", max_length=2000)
    specifications: Dict[str, str] = Field(default_factory=dict)
    suitable_crops: List[str] = Field(default_factory=list)
    crop_stages: List[str] = Field(default_factory=list)
    approved_label_problems: List[str] = Field(default_factory=list)
    label_instructions: str = Field(default="", max_length=1500)
    safety_precautions: str = Field(default="", max_length=1000)
    is_demo: bool = Field(default=False)
    is_trending: bool = Field(default=False)
    is_bestseller: bool = Field(default=False)
    is_active: bool = Field(default=True)

    @model_validator(mode="after")
    def validate_discount_price(self):
        if self.discount_price is not None and self.price > 0 and self.discount_price >= self.price:
            raise ValueError("Discount price must be less than the regular price.")
        return self


class ProductUpdate(BaseModel):
    name_en: Optional[str] = None
    name_hi: Optional[str] = None
    category_slug: Optional[str] = None
    brand: Optional[str] = None
    price: Optional[float] = Field(None, ge=0)
    discount_price: Optional[float] = Field(None, ge=0)
    discount_percent: Optional[float] = Field(None, ge=0, le=90)
    product_type: Optional[Literal["Seed", "Fertilizer", "Pesticide", "Other"]] = None
    unit: Optional[str] = None
    stock: Optional[int] = Field(None, ge=0)
    min_stock_level: Optional[int] = Field(None, ge=0)
    availability: Optional[str] = None
    image: Optional[str] = None
    gallery: Optional[List[str]] = None
    description_en: Optional[str] = None
    description_hi: Optional[str] = None
    specifications: Optional[Dict[str, str]] = None
    suitable_crops: Optional[List[str]] = None
    crop_stages: Optional[List[str]] = None
    approved_label_problems: Optional[List[str]] = None
    label_instructions: Optional[str] = Field(None, max_length=1500)
    safety_precautions: Optional[str] = Field(None, max_length=1000)
    is_demo: Optional[bool] = None
    is_trending: Optional[bool] = None
    is_bestseller: Optional[bool] = None
    is_active: Optional[bool] = None


class StockQuickUpdate(BaseModel):
    stock: int = Field(..., ge=0)
    min_stock_level: Optional[int] = Field(None, ge=0)


# --- Orders ---
class OrderItemInput(BaseModel):
    product_id: str
    quantity: int = Field(..., ge=1, le=500)


class OrderCreateRequest(BaseModel):
    customer_name: str = Field(..., min_length=2, max_length=120)
    customer_phone: str = Field(..., min_length=10, max_length=15)
    customer_email: Optional[str] = Field(default="", max_length=120)
    delivery_address: str = Field(..., min_length=5, max_length=400)
    fulfillment_type: str = Field(default="store_pickup")  # store_pickup | local_delivery
    notes: str = Field(default="", max_length=500)
    items: List[OrderItemInput] = Field(..., min_length=1)


class OrderStatusUpdate(BaseModel):
    status: str = Field(...)
    admin_note: Optional[str] = Field(default="", max_length=400)


# --- Offers ---
class OfferCreate(BaseModel):
    title_en: str = Field(..., min_length=2, max_length=140)
    title_hi: str = Field(default="", max_length=140)
    subtitle_en: str = Field(default="", max_length=300)
    subtitle_hi: str = Field(default="", max_length=300)
    badge: str = Field(default="Seasonal Offer", max_length=40)
    category_slug: Optional[str] = None
    is_demo: bool = Field(default=False)
    is_active: bool = Field(default=True)


class OfferUpdate(BaseModel):
    title_en: Optional[str] = None
    title_hi: Optional[str] = None
    subtitle_en: Optional[str] = None
    subtitle_hi: Optional[str] = None
    badge: Optional[str] = None
    category_slug: Optional[str] = None
    is_demo: Optional[bool] = None
    is_active: Optional[bool] = None


# --- Banners ---
class BannerCreate(BaseModel):
    title_en: str = Field(..., min_length=2, max_length=160)
    title_hi: str = Field(default="", max_length=160)
    subtitle_en: str = Field(default="", max_length=350)
    subtitle_hi: str = Field(default="", max_length=350)
    image: str = Field(default="/static/images/hero-farmer.jpg")
    cta_text_en: str = Field(default="Shop Now", max_length=40)
    cta_text_hi: str = Field(default="अभी खरीदें", max_length=40)
    cta_link: str = Field(default="/shop", max_length=200)
    placement: str = Field(default="hero")  # hero | announcement | promo
    is_active: bool = Field(default=True)


class BannerUpdate(BaseModel):
    title_en: Optional[str] = None
    title_hi: Optional[str] = None
    subtitle_en: Optional[str] = None
    subtitle_hi: Optional[str] = None
    image: Optional[str] = None
    cta_text_en: Optional[str] = None
    cta_text_hi: Optional[str] = None
    cta_link: Optional[str] = None
    placement: Optional[str] = None
    is_active: Optional[bool] = None


# --- Enquiries & Newsletter ---
class EnquiryCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=10, max_length=15)
    email: Optional[str] = Field(default="", max_length=120)
    subject: str = Field(default="General Enquiry", max_length=140)
    message: str = Field(..., min_length=5, max_length=2000)


class NewsletterSubscribe(BaseModel):
    email_or_phone: str = Field(..., min_length=5, max_length=140)


# --- Shop Info ---
class ShopInfoUpdate(BaseModel):
    brand_name: Optional[str] = None
    hindi_name: Optional[str] = None
    business_type: Optional[str] = None
    proprietor: Optional[str] = None
    contact_number: Optional[str] = None
    whatsapp_number: Optional[str] = None
    address_hi: Optional[str] = None
    address_en: Optional[str] = None
    announcement_en: Optional[str] = None
    announcement_hi: Optional[str] = None
    store_hours_en: Optional[str] = None
    store_hours_hi: Optional[str] = None
    weather_location_name: Optional[str] = None
    weather_lat: Optional[float] = None
    weather_lon: Optional[float] = None
    maps_embed_url: Optional[str] = None
    maps_directions_url: Optional[str] = None
    backup_interval_hours: Optional[int] = Field(None, ge=0, le=720)


# --- Reviews & Ratings ---
class ReviewCreate(BaseModel):
    product_id: Optional[str] = Field(default=None, max_length=80)  # None = store review
    rating: int = Field(..., ge=1, le=5)
    title: str = Field(default="", max_length=120)
    comment: str = Field(..., min_length=10, max_length=1200)


class ReviewModeration(BaseModel):
    status: str = Field(...)  # approved | rejected | hidden


# --- Admin Security ---
class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class AdminResetPasswordRequest(BaseModel):
    email: EmailStr
    recovery_key: str = Field(..., min_length=6, max_length=200)
    new_password: str = Field(..., min_length=8, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class VerifyOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class ResetPasswordWithOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_otp_password_strength(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirm password do not match. / नया और कन्फर्म पासवर्ड मेल नहीं खाते।")
        has_upper = any(c.isupper() for c in self.new_password)
        has_lower = any(c.islower() for c in self.new_password)
        has_digit = any(c.isdigit() for c in self.new_password)
        if not (has_upper and has_lower and has_digit):
            raise ValueError(
                "Password must be at least 8 characters with uppercase, lowercase, and a number. / पासवर्ड कम से कम 8 अक्षरों का हो जिसमें बड़ा अक्षर, छोटा अक्षर और संख्या शामिल हो।"
            )
        return self


class ResetPasswordConfirmRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_password_strength_and_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirm password do not match.")
        has_upper = any(c.isupper() for c in self.new_password)
        has_lower = any(c.islower() for c in self.new_password)
        has_digit = any(c.isdigit() for c in self.new_password)
        if not (has_upper and has_lower and has_digit):
            raise ValueError(
                "Password must be at least 8 characters and include uppercase, lowercase, and a number."
            )
        return self


# --- AI Assistant ---
class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class AIChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    language: str = Field(default="auto")  # auto | en | hi
    crop: Optional[str] = Field(default=None, max_length=80)
    topic: Optional[str] = Field(default=None, max_length=80)
    history: List[ChatTurn] = Field(default_factory=list)


class ProductRecommendationRequest(BaseModel):
    language: str = Field(default="en")  # en | hi
    crop: str = Field(..., min_length=1, max_length=100)
    location: str = Field(default="District Rewa, Madhya Pradesh", max_length=140)
    requirement: str = Field(..., min_length=1, max_length=120)
    crop_stage: str = Field(default="sowing", max_length=80)
    budget_max: Optional[float] = Field(default=None, ge=0)
    notes: str = Field(default="", max_length=600)
