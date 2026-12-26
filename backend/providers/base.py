"""Provider abstraction decoupling CineSniper from any single cinema website."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.models import Movie, ProviderCapabilities, SeatMap, Showtime, Venue


class ProviderError(Exception):
    """Base error for cinema provider failures."""


class ProviderTransientError(ProviderError):
    """Temporary network/5xx/rate-limit failure eligible for backoff & retry."""

    def __init__(self, message: str, retry_after_seconds: float | None = None, status_code: int | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
        self.status_code = status_code


class ProviderAuthExpiredError(ProviderError):
    """Provider returned 401/403 indicating session or auth expiry."""


class ProviderSchemaDriftError(ProviderError):
    """Provider response structure changed unexpectedly — fail safely."""


@dataclass(slots=True)
class CatalogueSnapshot:
    venues: list[Venue]
    movies: list[Movie]
    shows: list[Showtime]
    content_hash: str
    visibility_horizon_days: int | None = None
    not_modified: bool = False
    etag: str | None = None


class CinemaProvider(ABC):
    """Abstract interface implemented by STAR Cineplex live adapter & dry-run fixtures."""

    @abstractmethod
    def capabilities(self) -> ProviderCapabilities:
        """Declare what this provider genuinely supports."""

    @abstractmethod
    async def fetch_venues(self) -> list[Venue]:
        """Return active cinema branches."""

    @abstractmethod
    async def fetch_movies(self) -> list[Movie]:
        """Return now-showing and upcoming movie catalogue."""

    @abstractmethod
    async def fetch_shows(self, if_none_match: str | None = None) -> tuple[list[Showtime], str, str | None, bool]:
        """Return (shows, sha256_hash, etag, not_modified)."""

    @abstractmethod
    async def fetch_seat_map(self, show_id: str, pricing_hint: dict[str, int] | None = None) -> SeatMap:
        """Return live auditorium layout, pricing, and seat statuses for a showtime."""

    @abstractmethod
    def build_checkout_url(self, show_id: str) -> str:
        """Return official hosted seat/checkout URL for the showtime."""

    async def fetch_schedule_window_days(self) -> int | None:
        return None

    async def close(self) -> None:
        return None
