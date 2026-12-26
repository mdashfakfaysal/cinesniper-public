"""Live STAR Cineplex Bangladesh adapter targeting official api.kichole.com endpoints.

Verified on December 8, 2026:
- Canonical web storefront: https://starcineplex.com/
- Public read JSON API: https://api.kichole.com/{catalog,inventory,ticketing}/api/...
- Prices are integer paisa (100 paisa == 1 BDT).
- Unattended checkout is blocked by Cloudflare Turnstile login & SSLCommerz/BanglaQR payment auth.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any

import httpx

from app.config import Settings
from app.models import (
    AisleLayout,
    Movie,
    PriceTier,
    ProviderCapabilities,
    Seat,
    SeatMap,
    SeatStatus,
    SectionBand,
    Showtime,
    Venue,
)
from providers.base import (
    CinemaProvider,
    ProviderAuthExpiredError,
    ProviderSchemaDriftError,
    ProviderTransientError,
)
from security.network import assert_allowed_outbound_url

logger = logging.getLogger("cinesniper.provider.starcineplex")


def _bilingual_text(val: Any) -> tuple[str, str]:
    if isinstance(val, dict):
        en = str(val.get("en") or val.get("bn") or "").strip()
        bn = str(val.get("bn") or "").strip()
        return en, bn
    return str(val or "").strip(), ""


def _parse_retry_after(headers: httpx.Headers) -> float | None:
    raw = headers.get("Retry-After")
    if not raw:
        return None
    try:
        return max(1.0, float(raw.strip()))
    except ValueError:
        return 60.0


def _map_seat_status(raw_status: str, online_locked: bool, online_hold: bool) -> SeatStatus:
    s = (raw_status or "").strip().lower()
    if online_locked or online_hold or s in {"locked", "held", "hold", "reserved", "pending"}:
        return SeatStatus.LOCKED
    if s in {"available", "open", "free"}:
        return SeatStatus.AVAILABLE
    if s in {"booked", "sold", "occupied"}:
        return SeatStatus.BOOKED
    return SeatStatus.UNAVAILABLE


class StarCineplexProvider(CinemaProvider):
    """High-efficiency async HTTPX adapter for STAR Cineplex Bangladesh."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.api_base = settings.star_cineplex_api_base.rstrip("/")
        self.web_base = settings.star_cineplex_web_base.rstrip("/")
        self.org_id = settings.star_cineplex_org_id
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.http_timeout_seconds, connect=5.0),
            http2=False,
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            headers={
                "Accept": "application/json",
                "User-Agent": "CineSniper/1.0 (+local-personal-monitor)",
                "Origin": self.web_base,
                "Referer": f"{self.web_base}/showtimes",
            },
        )

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="star_cineplex_bd",
            display_name="STAR Cineplex Bangladesh (Live)",
            is_simulated=False,
            supports_public_catalogue=True,
            supports_live_seat_map=True,
            supports_assisted_checkout_link=True,
            supports_programmatic_seat_hold=False,
            supports_unattended_auto_purchase=False,
            unattended_blocker_reason=(
                "STAR Cineplex enforces Cloudflare Turnstile on login (starcineplex.com/login) "
                "and interactive hosted SSLCommerz / BanglaQR payment authentication (OTP/3-D Secure/PIN). "
                "CineSniper prepares optimal seats and official checkout links without bypassing controls."
            ),
            max_seats_per_booking=10,
            hold_duration_minutes=2,
            currency="BDT",
        )

    async def _get_json(self, path: str, extra_headers: dict[str, str] | None = None) -> tuple[Any, httpx.Headers, bytes, bool]:
        url = assert_allowed_outbound_url(f"{self.api_base}{path}")
        try:
            resp = await self._client.get(url, headers=extra_headers)
        except httpx.TimeoutException as exc:
            raise ProviderTransientError(f"Timeout requesting {path}") from exc
        except httpx.HTTPError as exc:
            raise ProviderTransientError(f"Network error requesting {path}: {exc}") from exc

        if resp.status_code == 304:
            return None, resp.headers, b"", True
        if resp.status_code in (401, 403):
            raise ProviderAuthExpiredError(f"Provider returned HTTP {resp.status_code} on {path}")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise ProviderTransientError(
                f"Provider returned HTTP {resp.status_code} on {path}",
                retry_after_seconds=_parse_retry_after(resp.headers),
                status_code=resp.status_code,
            )
        if resp.status_code != 200:
            raise ProviderTransientError(f"Unexpected HTTP {resp.status_code} on {path}", status_code=resp.status_code)

        raw = resp.content
        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderSchemaDriftError(f"Non-JSON response received from {path}") from exc
        return data, resp.headers, raw, False

    async def fetch_venues(self) -> list[Venue]:
        data, _, _, _ = await self._get_json("/catalog/api/venues")
        if not isinstance(data, list):
            raise ProviderSchemaDriftError("Expected list from /catalog/api/venues")
        venues: list[Venue] = []
        for item in data:
            if not isinstance(item, dict) or "id" not in item or "name" not in item:
                raise ProviderSchemaDriftError("Venue object missing required keys (id, name)")
            en, bn = _bilingual_text(item["name"])
            addr_en, _ = _bilingual_text(item.get("address"))
            venues.append(
                Venue(
                    id=str(item["id"]),
                    short_code=str(item.get("shortCode") or "").strip(),
                    slug=str(item.get("slug") or "").strip(),
                    name=en,
                    name_bn=bn,
                    city=str(item.get("cityName") or "").strip(),
                    address=addr_en,
                    is_active=bool(item.get("isActive", True)),
                    legacy_location_id=item.get("cineplexbdLocationId"),
                )
            )
        return venues

    async def fetch_movies(self) -> list[Movie]:
        data, _, _, _ = await self._get_json("/catalog/api/movies")
        if not isinstance(data, list):
            raise ProviderSchemaDriftError("Expected list from /catalog/api/movies")
        movies: list[Movie] = []
        for item in data:
            if not isinstance(item, dict) or "id" not in item or "title" not in item:
                raise ProviderSchemaDriftError("Movie object missing required keys (id, title)")
            en, bn = _bilingual_text(item["title"])
            syn_en, _ = _bilingual_text(item.get("synopsis"))
            movies.append(
                Movie(
                    id=str(item["id"]),
                    title=en,
                    title_bn=bn,
                    slug=str(item.get("slug") or "").strip(),
                    synopsis=syn_en,
                    poster_url=str(item.get("posterUrl") or "").strip(),
                    duration_minutes=item.get("duration"),
                    release_date=item.get("releaseDate"),
                    local_release_date=item.get("localReleaseDate"),
                    language=str(item.get("language") or "").strip(),
                    genres=[str(g) for g in (item.get("genres") or [])],
                    formats=[str(f) for f in (item.get("formats") or [])],
                    is_now_showing=bool(item.get("isNowShowing", False)),
                    is_upcoming=bool(item.get("isUpcoming", False)),
                    tmdb_id=item.get("tmdbId"),
                )
            )
        return movies

    async def fetch_shows(self, if_none_match: str | None = None) -> tuple[list[Showtime], str, str | None, bool]:
        headers = {"If-None-Match": if_none_match} if if_none_match else None
        data, resp_headers, raw, not_modified = await self._get_json("/inventory/api/shows", extra_headers=headers)
        etag = resp_headers.get("ETag")
        if not_modified:
            return [], "", etag, True
        if not isinstance(data, list):
            raise ProviderSchemaDriftError("Expected list from /inventory/api/shows")

        digest = hashlib.sha256(raw).hexdigest()
        shows: list[Showtime] = []
        for item in data:
            if not isinstance(item, dict) or not {"id", "movieId", "venueId", "date", "time"}.issubset(item.keys()):
                raise ProviderSchemaDriftError("Show object missing required keys (id, movieId, venueId, date, time)")
            pricing = [
                PriceTier(category=str(p["category"]).lower(), price_paisa=int(p["price"]))
                for p in (item.get("pricing") or [])
                if isinstance(p, dict) and "category" in p and "price" in p
            ]
            pr = item.get("priceRange") or {}
            min_p = int(pr.get("minPaisa") or (min((p.price_paisa for p in pricing), default=0)))
            max_p = int(pr.get("maxPaisa") or (max((p.price_paisa for p in pricing), default=0)))
            show_id = str(item["id"])
            shows.append(
                Showtime(
                    id=show_id,
                    movie_id=str(item["movieId"]),
                    venue_id=str(item["venueId"]),
                    hall_id=str(item.get("hallId") or ""),
                    seat_map_id=str(item.get("seatMapId") or ""),
                    date=str(item["date"]),
                    time=str(item["time"]),
                    format=str(item.get("format") or "2D"),
                    language=str(item.get("language") or "en"),
                    status=str(item.get("status") or "Selling"),
                    total_seats=int(item.get("totalSeats") or 0),
                    available_seats=int(item.get("availableSeats") or 0),
                    hold_duration_minutes=int(item.get("holdDurationMinutes") or 2),
                    online_sales_cutoff_minutes=item.get("effectiveOnlineSalesCutoffMinutes")
                    or item.get("onlineSalesCutoffMinutes"),
                    pricing=pricing,
                    min_price_paisa=min_p,
                    max_price_paisa=max_p,
                    booking_url=self.build_checkout_url(show_id),
                    is_simulated=False,
                )
            )
        return shows, digest, etag, False

    async def fetch_seat_map(self, show_id: str, pricing_hint: dict[str, int] | None = None) -> SeatMap:
        pricing: dict[str, int] = dict(pricing_hint or {})
        if not pricing:
            detail, _, _, _ = await self._get_json(f"/inventory/api/shows/{show_id}")
            if isinstance(detail, dict):
                for p in detail.get("pricing") or []:
                    if isinstance(p, dict) and "category" in p and "price" in p:
                        pricing[str(p["category"]).lower()] = int(p["price"])

        data, _, _, _ = await self._get_json(f"/inventory/api/shows/{show_id}/availability")
        if not isinstance(data, dict) or "seats" not in data or not isinstance(data["seats"], list):
            raise ProviderSchemaDriftError(f"Availability payload for show {show_id} missing 'seats' list")

        couple_ids: set[str] = set()
        raw_couples = data.get("coupleSeats")
        if isinstance(raw_couples, list):
            for entry in raw_couples:
                if isinstance(entry, str):
                    couple_ids.add(entry)
                elif isinstance(entry, dict):
                    for key in ("seatId", "leftSeatId", "rightSeatId", "id"):
                        if entry.get(key):
                            couple_ids.add(str(entry[key]))

        seats: list[Seat] = []
        for s in data["seats"]:
            if not isinstance(s, dict) or not {"seatId", "row", "column"}.issubset(s.keys()):
                raise ProviderSchemaDriftError("Seat entry missing seatId/row/column")
            cat = str(s.get("category") or "regular").lower()
            seat_id = str(s["seatId"])
            seats.append(
                Seat(
                    seat_id=seat_id,
                    row=str(s["row"]).upper(),
                    column=int(s["column"]),
                    label=str(s.get("label") or seat_id),
                    category=cat,
                    price_paisa=pricing.get(cat, 0),
                    status=_map_seat_status(
                        str(s.get("status") or ""),
                        bool(s.get("onlineLocked", False)),
                        bool(s.get("onlineHold", False)),
                    ),
                    width=int(s.get("width") or 1),
                    wheelchair=bool(s.get("wheelchair", False)),
                    couple_seat=(seat_id in couple_ids) or (int(s.get("width") or 1) >= 2),
                    online_locked=bool(s.get("onlineLocked", False)),
                    hold_until_utc=s.get("holdUntilUtc") or s.get("lockedUntil"),
                )
            )

        ori = data.get("orientation") or {}
        aisle = data.get("aisleLayout") or {}
        bands = [
            SectionBand(name=str(b.get("name") or ""), rows=[str(r).upper() for r in (b.get("rows") or [])])
            for b in (data.get("sectionBands") or [])
            if isinstance(b, dict)
        ]

        return SeatMap(
            show_id=str(data.get("showId") or show_id),
            total_seats=int(data.get("totalSeats") or len(seats)),
            available_seats=int(data.get("availableSeats") or sum(1 for x in seats if x.status == SeatStatus.AVAILABLE)),
            locked_seats=int(data.get("lockedSeats") or sum(1 for x in seats if x.status == SeatStatus.LOCKED)),
            booked_seats=int(data.get("bookedSeats") or sum(1 for x in seats if x.status == SeatStatus.BOOKED)),
            online_sales_open=bool(data.get("onlineSalesOpen", True)),
            sales_window_open=bool(data.get("salesWindowOpen", True)),
            reverse_row_order=bool(ori.get("reverseRowOrder", False)),
            reverse_column_order=bool(ori.get("reverseColumnOrder", False)),
            aisle_layout=AisleLayout(
                aisles_are_authoritative=bool(aisle.get("aislesAreAuthoritative", True)),
                aisle_after_rows=[str(r).upper() for r in (aisle.get("aisleAfterRows") or [])],
                aisle_after_columns=[int(c) for c in (aisle.get("aisleAfterColumns") or [])],
            ),
            section_bands=bands,
            seats=seats,
            pricing=pricing,
            is_simulated=False,
        )

    async def fetch_schedule_window_days(self) -> int | None:
        try:
            data, _, _, _ = await self._get_json(f"/ticketing/api/orgs/{self.org_id}/online-schedule-window")
            if isinstance(data, dict) and "visibilityHorizonDays" in data:
                return int(data["visibilityHorizonDays"])
        except Exception as exc:
            logger.debug("Schedule window lookup failed: %s", exc)
        return None

    def build_checkout_url(self, show_id: str) -> str:
        return f"{self.web_base}/shows/{show_id}/seats"

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
