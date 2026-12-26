"""Deterministic dry-run fixture provider (clearly labeled SIMULATED)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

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
from providers.base import CinemaProvider, ProviderTransientError


class DryRunProvider(CinemaProvider):
    """Loads realistic STAR Cineplex-structured fixtures for zero-network dry-run & QA."""

    def __init__(self, fixture_path: Path) -> None:
        self.fixture_path = fixture_path
        self._data = json.loads(fixture_path.read_text(encoding="utf-8"))
        self._dynamic_shows: list[Showtime] | None = None

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="dry_run_simulated",
            display_name="STAR Cineplex (SIMULATED DRY-RUN)",
            is_simulated=True,
            supports_public_catalogue=True,
            supports_live_seat_map=True,
            supports_assisted_checkout_link=True,
            supports_programmatic_seat_hold=True,
            supports_unattended_auto_purchase=False,
            unattended_blocker_reason="Dry-run mode never executes real purchases (SIMULATED DATA).",
            max_seats_per_booking=10,
            hold_duration_minutes=2,
            currency="BDT",
        )

    def inject_release(self, show: Showtime) -> None:
        """Helper for tests & dry-run demos to simulate a sudden ticket drop."""
        base = self._load_shows()
        self._dynamic_shows = base + [show.model_copy(update={"is_simulated": True})]

    def _load_shows(self) -> list[Showtime]:
        if self._dynamic_shows is not None:
            return list(self._dynamic_shows)
        shows: list[Showtime] = []
        for s in self._data.get("shows", []):
            pricing = [PriceTier(**p) for p in s.get("pricing", [])]
            shows.append(
                Showtime(
                    id=s["id"],
                    movie_id=s["movie_id"],
                    venue_id=s["venue_id"],
                    hall_id=s.get("hall_id", "hall-1"),
                    seat_map_id=s.get("seat_map_id", "map-1"),
                    date=s["date"],
                    time=s["time"],
                    format=s.get("format", "2D"),
                    language=s.get("language", "en"),
                    status=s.get("status", "Selling"),
                    total_seats=s.get("total_seats", 72),
                    available_seats=s.get("available_seats", 50),
                    hold_duration_minutes=2,
                    pricing=pricing,
                    min_price_paisa=min((p.price_paisa for p in pricing), default=40000),
                    max_price_paisa=max((p.price_paisa for p in pricing), default=60000),
                    booking_url=self.build_checkout_url(s["id"]),
                    is_simulated=True,
                )
            )
        return shows

    async def fetch_venues(self) -> list[Venue]:
        return [Venue(**v) for v in self._data.get("venues", [])]

    async def fetch_movies(self) -> list[Movie]:
        return [Movie(**m) for m in self._data.get("movies", [])]

    async def fetch_shows(self, if_none_match: str | None = None) -> tuple[list[Showtime], str, str | None, bool]:
        shows = self._load_shows()
        raw = json.dumps([s.model_dump() for s in shows], sort_keys=True).encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        if if_none_match and if_none_match == digest:
            return [], digest, digest, True
        return shows, digest, digest, False

    async def fetch_seat_map(self, show_id: str, pricing_hint: dict[str, int] | None = None) -> SeatMap:
        seat_maps = self._data.get("seat_maps", {})
        raw_map = seat_maps.get(show_id) or seat_maps.get("default")
        if not raw_map:
            raise ProviderTransientError(f"No simulated seat map found for {show_id}")
        pricing = dict(raw_map.get("pricing", {}))
        if pricing_hint:
            pricing.update(pricing_hint)
        seats = [
            Seat(
                seat_id=s["seat_id"],
                row=s["row"],
                column=s["column"],
                label=s.get("label", s["seat_id"]),
                category=s["category"],
                price_paisa=s.get("price_paisa", pricing.get(s["category"], 40000)),
                status=SeatStatus(s.get("status", "available")),
                width=s.get("width", 1),
                wheelchair=s.get("wheelchair", False),
                couple_seat=s.get("couple_seat", False),
            )
            for s in raw_map["seats"]
        ]
        return SeatMap(
            show_id=show_id,
            total_seats=len(seats),
            available_seats=sum(1 for x in seats if x.status == SeatStatus.AVAILABLE),
            locked_seats=sum(1 for x in seats if x.status == SeatStatus.LOCKED),
            booked_seats=sum(1 for x in seats if x.status == SeatStatus.BOOKED),
            online_sales_open=True,
            sales_window_open=True,
            reverse_row_order=raw_map.get("reverse_row_order", False),
            reverse_column_order=raw_map.get("reverse_column_order", False),
            aisle_layout=AisleLayout(**raw_map.get("aisle_layout", {})),
            section_bands=[SectionBand(**b) for b in raw_map.get("section_bands", [])],
            seats=seats,
            pricing=pricing,
            is_simulated=True,
        )

    async def fetch_schedule_window_days(self) -> int | None:
        return 3

    def build_checkout_url(self, show_id: str) -> str:
        return f"https://starcineplex.com/shows/{show_id}/seats?simulated=1"
