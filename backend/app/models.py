"""Domain models for CineSniper — aligned with verified STAR Cineplex live schemas."""
from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class BookingMode(StrEnum):
    INSTANT_ALERT = "instant_alert"
    ASSISTED_BOOKING = "assisted_booking"
    AUTO_PURCHASE = "auto_purchase"


class BookingState(StrEnum):
    WATCHING = "WATCHING"
    MOVIE_DISCOVERED = "MOVIE_DISCOVERED"
    SHOWTIME_AVAILABLE = "SHOWTIME_AVAILABLE"
    SHOWTIME_MATCHED = "SHOWTIME_MATCHED"
    SEATS_EVALUATED = "SEATS_EVALUATED"
    BOOKING_PREPARED = "BOOKING_PREPARED"
    SEATS_RESERVED = "SEATS_RESERVED"
    AWAITING_AUTHORIZATION = "AWAITING_AUTHORIZATION"
    PAYMENT_PENDING = "PAYMENT_PENDING"
    CONFIRMATION_PENDING = "CONFIRMATION_PENDING"
    BOOKING_CONFIRMED = "BOOKING_CONFIRMED"
    FAILED_RECOVERABLE = "FAILED_RECOVERABLE"
    FAILED_TERMINAL = "FAILED_TERMINAL"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class WatchlistStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    EXPIRED = "expired"


class SeatStatus(StrEnum):
    AVAILABLE = "available"
    LOCKED = "locked"
    BOOKED = "booked"
    UNAVAILABLE = "unavailable"


class ProviderCapabilities(BaseModel):
    provider_id: str
    display_name: str
    is_simulated: bool = False
    supports_public_catalogue: bool = True
    supports_live_seat_map: bool = True
    supports_assisted_checkout_link: bool = True
    supports_programmatic_seat_hold: bool = False
    supports_unattended_auto_purchase: bool = False
    unattended_blocker_reason: str | None = None
    max_seats_per_booking: int = 10
    hold_duration_minutes: int = 2
    currency: str = "BDT"


class Venue(BaseModel):
    id: str
    short_code: str
    slug: str
    name: str
    name_bn: str = ""
    city: str = ""
    address: str = ""
    is_active: bool = True
    legacy_location_id: int | None = None


class Movie(BaseModel):
    id: str
    title: str
    title_bn: str = ""
    slug: str
    synopsis: str = ""
    poster_url: str = ""
    duration_minutes: int | None = None
    release_date: str | None = None
    local_release_date: str | None = None
    language: str = ""
    genres: list[str] = Field(default_factory=list)
    formats: list[str] = Field(default_factory=list)
    is_now_showing: bool = False
    is_upcoming: bool = False
    tmdb_id: int | None = None


class PriceTier(BaseModel):
    category: str
    price_paisa: int


class Showtime(BaseModel):
    id: str
    movie_id: str
    venue_id: str
    hall_id: str = ""
    seat_map_id: str = ""
    date: str  # YYYY-MM-DD in Asia/Dhaka
    time: str  # HH:MM 24h in Asia/Dhaka
    format: str = "2D"
    language: str = "en"
    status: str = "Selling"
    total_seats: int = 0
    available_seats: int = 0
    hold_duration_minutes: int = 2
    online_sales_cutoff_minutes: int | None = None
    pricing: list[PriceTier] = Field(default_factory=list)
    min_price_paisa: int = 0
    max_price_paisa: int = 0
    booking_url: str = ""
    is_simulated: bool = False


class Seat(BaseModel):
    seat_id: str
    row: str
    column: int
    label: str
    category: str
    price_paisa: int
    status: SeatStatus
    width: int = 1
    wheelchair: bool = False
    couple_seat: bool = False
    online_locked: bool = False
    hold_until_utc: str | None = None


class AisleLayout(BaseModel):
    aisles_are_authoritative: bool = True
    aisle_after_rows: list[str] = Field(default_factory=list)
    aisle_after_columns: list[int] = Field(default_factory=list)


class SectionBand(BaseModel):
    name: str
    rows: list[str] = Field(default_factory=list)


class SeatMap(BaseModel):
    show_id: str
    total_seats: int
    available_seats: int
    locked_seats: int = 0
    booked_seats: int = 0
    online_sales_open: bool = True
    sales_window_open: bool = True
    reverse_row_order: bool = False
    reverse_column_order: bool = False
    aisle_layout: AisleLayout = Field(default_factory=AisleLayout)
    section_bands: list[SectionBand] = Field(default_factory=list)
    seats: list[Seat] = Field(default_factory=list)
    pricing: dict[str, int] = Field(default_factory=dict)  # category -> paisa
    is_simulated: bool = False


class SeatWeights(BaseModel):
    horizontal_center: float = 0.30
    vertical_distance: float = 0.30
    adjacency: float = 0.15
    user_preference: float = 0.15
    category_value: float = 0.10


class SeatPreferences(BaseModel):
    ticket_count: int = Field(default=2, ge=1, le=10)
    max_total_budget_paisa: int | None = Field(default=None, ge=0)
    preferred_categories: list[str] = Field(default_factory=list)
    preferred_rows: list[str] = Field(default_factory=list)
    prohibited_rows: list[str] = Field(default_factory=list)
    preferred_seats: list[str] = Field(default_factory=list)
    require_adjacent: bool = True
    allow_alternatives: bool = True
    allow_wheelchair: bool = False
    prefer_couple_seats: bool = False
    ideal_depth_ratio: float = Field(default=0.62, ge=0.1, le=0.95)
    weights: SeatWeights = Field(default_factory=SeatWeights)


class SeatRecommendation(BaseModel):
    rank: int
    seats: list[Seat]
    seat_labels: list[str]
    row: str
    category: str
    total_price_paisa: int
    total_price_display: str
    score: float
    is_adjacent: bool
    is_preferred_match: bool
    reasons: list[str]
    score_breakdown: dict[str, float] = Field(default_factory=dict)


class WatchlistCreate(BaseModel):
    movie_title: str = Field(min_length=1, max_length=200)
    alternative_titles: list[str] = Field(default_factory=list)
    preferred_branches: list[str] = Field(default_factory=list)  # venue IDs, short codes, or names
    allow_alternative_branches: bool = False
    preferred_dates: list[str] = Field(default_factory=list)  # YYYY-MM-DD
    opening_day_only: bool = False
    first_available_screening: bool = False
    preferred_showtimes: list[str] = Field(default_factory=list)  # e.g. ["17:00-21:30"] or ["19:30"]
    alternative_showtimes: list[str] = Field(default_factory=list)
    preferred_formats: list[str] = Field(default_factory=list)  # e.g. ["2D", "3D"]
    ticket_count: int = Field(default=2, ge=1, le=10)
    max_total_budget_bdt: int = Field(default=2000, ge=100, le=50000)
    preferred_seat_category: str | None = None
    preferred_rows: list[str] = Field(default_factory=list)
    prohibited_rows: list[str] = Field(default_factory=list)
    preferred_seats: list[str] = Field(default_factory=list)
    require_adjacent: bool = True
    allow_alternative_seats: bool = True
    notify_telegram: bool = True
    notify_desktop: bool = True
    booking_mode: BookingMode = BookingMode.ASSISTED_BOOKING
    expires_at: str | None = None  # YYYY-MM-DD
    auto_purchase_opt_in: bool = False


class WatchlistUpdate(BaseModel):
    movie_title: str | None = None
    alternative_titles: list[str] | None = None
    preferred_branches: list[str] | None = None
    allow_alternative_branches: bool | None = None
    preferred_dates: list[str] | None = None
    opening_day_only: bool | None = None
    first_available_screening: bool | None = None
    preferred_showtimes: list[str] | None = None
    alternative_showtimes: list[str] | None = None
    preferred_formats: list[str] | None = None
    ticket_count: int | None = Field(default=None, ge=1, le=10)
    max_total_budget_bdt: int | None = Field(default=None, ge=100, le=50000)
    preferred_seat_category: str | None = None
    preferred_rows: list[str] | None = None
    prohibited_rows: list[str] | None = None
    preferred_seats: list[str] | None = None
    require_adjacent: bool | None = None
    allow_alternative_seats: bool | None = None
    notify_telegram: bool | None = None
    notify_desktop: bool | None = None
    booking_mode: BookingMode | None = None
    status: WatchlistStatus | None = None
    expires_at: str | None = None
    auto_purchase_opt_in: bool | None = None


class WatchlistRecord(WatchlistCreate):
    id: str
    status: WatchlistStatus = WatchlistStatus.ACTIVE
    matched_movie_id: str | None = None
    matched_movie_title: str | None = None
    match_confidence: float = 0.0
    created_at: str
    updated_at: str


class BookingRecord(BaseModel):
    id: str
    idempotency_key: str
    watchlist_id: str | None = None
    provider_id: str
    mode: BookingMode
    state: BookingState
    movie_id: str
    movie_title: str
    venue_id: str
    venue_name: str
    show_id: str
    show_date: str
    show_time: str
    show_format: str = "2D"
    seat_labels: list[str] = Field(default_factory=list)
    seat_category: str = ""
    ticket_count: int = 0
    total_price_paisa: int = 0
    total_price_display: str = "৳0"
    currency: str = "BDT"
    checkout_url: str = ""
    provider_reference: str | None = None
    failure_reason: str | None = None
    is_simulated: bool = False
    state_history: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str
    updated_at: str
