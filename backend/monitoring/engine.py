"""High-efficiency async ticket release detection engine.

Key performance & reliability properties:
- One shared GET /inventory/api/shows serves all simultaneous watchlists.
- Zero permanently running browsers; pure async HTTPX connection reuse.
- SHA-256 content-hash diffing + conditional ETag forwarding.
- Adaptive polling within respectful bounds near release dates.
- Circuit breaker, Retry-After compliance, auth-expiry & schema-drift detection.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Awaitable

from app.config import Settings
from app.database import Database
from app.matcher import match_movie_to_watchlist, match_showtimes_for_watchlist
from app.models import BookingRecord, Movie, Showtime, Venue, WatchlistRecord, WatchlistStatus
from booking.orchestrator import BookingOrchestrator
from monitoring.circuit_breaker import CircuitBreaker
from providers.base import (
    CinemaProvider,
    ProviderAuthExpiredError,
    ProviderSchemaDriftError,
    ProviderTransientError,
)

logger = logging.getLogger("cinesniper.monitor")

NotifyCallback = Callable[[WatchlistRecord, BookingRecord], Awaitable[None]]


class MonitoringEngine:
    """Long-running resilient ticket release detector."""

    def __init__(
        self,
        db: Database,
        provider: CinemaProvider,
        orchestrator: BookingOrchestrator,
        settings: Settings,
        on_booking_ready: NotifyCallback | None = None,
    ) -> None:
        self.db = db
        self.provider = provider
        self.orchestrator = orchestrator
        self.settings = settings
        self.on_booking_ready = on_booking_ready

        self.breaker = CircuitBreaker()
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._started_at: float | None = None

        # Shared in-memory catalogue cache
        self.venues: list[Venue] = []
        self.movies: list[Movie] = []
        self.shows: list[Showtime] = []
        self.visibility_horizon_days: int | None = None
        self._catalogue_refreshed_at: float = 0.0
        self._last_shows_hash: str | None = db.kv_get("last_shows_hash")
        self._last_etag: str | None = None

        # Runtime telemetry
        self.total_polls: int = 0
        self.total_requests: int = 0
        self.total_errors: int = 0
        self.total_detections: int = 0
        self.last_poll_at: str | None = None
        self.last_provider_latency_ms: float | None = None
        self.last_processing_latency_ms: float | None = None
        self.last_error: str | None = None
        self.schema_drift_detected: bool = False
        self.auth_expired: bool = False
        self.detected_releases: list[dict[str, Any]] = []

    @property
    def is_running(self) -> bool:
        return self._running and self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.is_running:
            return
        self._running = True
        self._started_at = time.monotonic()
        self._task = asyncio.create_task(self._run_loop(), name="cinesniper-monitor")
        logger.info("Monitoring engine started (provider=%s)", self.provider.capabilities().provider_id)

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Monitoring engine stopped")

    def compute_adaptive_interval(self, active_watchlists: list[WatchlistRecord]) -> int:
        """Within respectful bounds, tighten polling when a target release is within 48 hours."""
        normal = self.settings.poll_interval_seconds
        fast = self.settings.release_poll_interval_seconds
        if not active_watchlists:
            return normal

        today = datetime.now(self.settings.tz).date()
        near_dates = {(today + timedelta(days=d)).isoformat() for d in range(3)}
        movies_by_id = {m.id: m for m in self.movies}

        for wl in active_watchlists:
            if any(d in near_dates for d in wl.preferred_dates):
                return fast
            if wl.matched_movie_id and wl.matched_movie_id in movies_by_id:
                m = movies_by_id[wl.matched_movie_id]
                rel = (m.local_release_date or m.release_date or "")[:10]
                if rel in near_dates:
                    return fast
        return normal

    def _expire_stale_watchlists(self, watchlists: list[WatchlistRecord]) -> list[WatchlistRecord]:
        today_str = datetime.now(self.settings.tz).strftime("%Y-%m-%d")
        active: list[WatchlistRecord] = []
        for wl in watchlists:
            if wl.expires_at and wl.expires_at < today_str:
                from app.models import WatchlistUpdate

                self.db.update_watchlist(wl.id, WatchlistUpdate(status=WatchlistStatus.EXPIRED))
                continue
            active.append(wl)
        return active

    async def refresh_catalogue(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and self.venues and self.movies and (now - self._catalogue_refreshed_at) < 300.0:
            return
        venues, movies, window = await asyncio.gather(
            self.provider.fetch_venues(),
            self.provider.fetch_movies(),
            self.provider.fetch_schedule_window_days(),
        )
        self.total_requests += 3
        self.venues = venues
        self.movies = movies
        self.visibility_horizon_days = window
        self._catalogue_refreshed_at = now

    async def poll_once(self, force_evaluate: bool = False) -> dict[str, Any]:
        """Execute a single monitoring tick and return measured latency & outcome."""
        if not self.breaker.allow_request():
            return {"status": "circuit_open", "breaker": self.breaker.snapshot()}

        self.total_polls += 1
        t_net_start = time.perf_counter()

        try:
            await self.refresh_catalogue(force=not self.movies)
            shows, digest, etag, not_modified = await self.provider.fetch_shows(if_none_match=self._last_etag)
            self.total_requests += 1
            provider_ms = round((time.perf_counter() - t_net_start) * 1000.0, 2)
            self.last_provider_latency_ms = provider_ms
            self.last_poll_at = datetime.now(timezone.utc).isoformat()
            self.breaker.record_success()
            self.schema_drift_detected = False
            self.auth_expired = False
            self.last_error = None
            if etag:
                self._last_etag = etag

            # If unchanged, avoid unnecessary downstream DB/matching work
            content_unchanged = not_modified or (digest and digest == self._last_shows_hash)
            if not not_modified:
                self.shows = shows

            t_proc_start = time.perf_counter()
            new_show_ids: list[str] = []
            if not content_unchanged and self.shows:
                new_show_ids = self.db.record_seen_shows(
                    [(s.id, s.movie_id, s.venue_id, s.date, s.time, s.available_seats) for s in self.shows]
                )
                self._last_shows_hash = digest
                self.db.kv_set("last_shows_hash", digest)

            bookings_created: list[BookingRecord] = []
            active_watchlists = self._expire_stale_watchlists(self.db.list_watchlists(status=WatchlistStatus.ACTIVE))

            if active_watchlists and (not content_unchanged or force_evaluate or new_show_ids):
                venues_by_id = {v.id: v for v in self.venues}
                for wl in active_watchlists:
                    match = match_movie_to_watchlist(wl, self.movies)
                    if not match:
                        continue
                    if wl.matched_movie_id != match.movie.id or abs(wl.match_confidence - match.confidence) > 0.01:
                        self.db.set_watchlist_match(wl.id, match.movie.id, match.movie.title, match.confidence)

                    matched_shows = match_showtimes_for_watchlist(
                        wl, match.movie, self.shows, self.venues, self.settings.tz
                    )
                    if not matched_shows:
                        continue

                    for ms in matched_shows:
                        venue = venues_by_id.get(ms.show.venue_id)
                        if not venue:
                            continue
                        booking = await self.orchestrator.process_matched_showtime(
                            wl,
                            match.movie,
                            venue,
                            ms.show,
                            match_is_certain=match.is_certain,
                        )
                        if booking is not None:
                            bookings_created.append(booking)
                            self.total_detections += 1
                            release_info = {
                                "detected_at": datetime.now(timezone.utc).isoformat(),
                                "watchlist_id": wl.id,
                                "movie_title": match.movie.title,
                                "venue_name": venue.name,
                                "show_date": ms.show.date,
                                "show_time": ms.show.time,
                                "booking_id": booking.id,
                                "state": booking.state.value,
                                "seats": booking.seat_labels,
                                "total_price_display": booking.total_price_display,
                                "is_simulated": booking.is_simulated,
                            }
                            self.detected_releases.insert(0, release_info)
                            self.detected_releases = self.detected_releases[:50]
                            if self.on_booking_ready:
                                await self.on_booking_ready(wl, booking)
                            # Stop evaluating further shows for this watchlist once one succeeded/prepared
                            if booking.state.value in {"BOOKING_PREPARED", "AWAITING_AUTHORIZATION", "BOOKING_CONFIRMED"}:
                                break

            proc_ms = round((time.perf_counter() - t_proc_start) * 1000.0, 2)
            self.last_processing_latency_ms = proc_ms
            self.db.log_analytics(
                "poll_cycle",
                latency_ms=proc_ms,
                payload={
                    "provider_ms": provider_ms,
                    "shows_count": len(self.shows),
                    "new_shows": len(new_show_ids),
                    "unchanged": content_unchanged,
                    "bookings_triggered": len(bookings_created),
                },
            )
            return {
                "status": "ok",
                "provider_ms": provider_ms,
                "processing_ms": proc_ms,
                "shows_count": len(self.shows),
                "new_shows": len(new_show_ids),
                "unchanged": content_unchanged,
                "bookings_triggered": len(bookings_created),
            }

        except ProviderAuthExpiredError as exc:
            self.total_errors += 1
            self.auth_expired = True
            self.last_error = str(exc)
            delay = self.breaker.record_failure(retry_after_seconds=60.0)
            self.db.log_analytics("provider_auth_expired", payload={"error": str(exc), "backoff_s": delay})
            logger.error("Provider authentication expired: %s", exc)
            return {"status": "auth_expired", "error": str(exc), "backoff_s": delay}

        except ProviderSchemaDriftError as exc:
            self.total_errors += 1
            self.schema_drift_detected = True
            self.last_error = str(exc)
            delay = self.breaker.record_failure(retry_after_seconds=120.0)
            self.db.log_analytics("schema_drift", payload={"error": str(exc), "backoff_s": delay})
            logger.error("Website/API schema drift detected — failing safely: %s", exc)
            return {"status": "schema_drift", "error": str(exc), "backoff_s": delay}

        except ProviderTransientError as exc:
            self.total_errors += 1
            self.last_error = str(exc)
            delay = self.breaker.record_failure(retry_after_seconds=exc.retry_after_seconds)
            self.db.log_analytics("provider_transient_error", payload={"error": str(exc), "backoff_s": delay})
            logger.warning("Transient provider error (backoff %.1fs): %s", delay, exc)
            return {"status": "transient_error", "error": str(exc), "backoff_s": delay}

        except Exception as exc:
            self.total_errors += 1
            self.last_error = f"Unexpected monitor error: {type(exc).__name__}: {exc}"
            delay = self.breaker.record_failure()
            logger.exception("Unexpected error during monitoring poll")
            return {"status": "error", "error": self.last_error, "backoff_s": delay}

    async def _run_loop(self) -> None:
        while self._running:
            await self.poll_once()
            active = self.db.list_watchlists(status=WatchlistStatus.ACTIVE)
            sleep_s = self.compute_adaptive_interval(active)
            try:
                await asyncio.sleep(sleep_s)
            except asyncio.CancelledError:
                break

    def status_snapshot(self) -> dict[str, Any]:
        uptime = round(time.monotonic() - self._started_at, 1) if self._started_at and self.is_running else 0.0
        return {
            "running": self.is_running,
            "uptime_seconds": uptime,
            "provider": self.provider.capabilities().model_dump(),
            "total_polls": self.total_polls,
            "total_requests": self.total_requests,
            "total_errors": self.total_errors,
            "total_detections": self.total_detections,
            "last_poll_at": self.last_poll_at,
            "last_provider_latency_ms": self.last_provider_latency_ms,
            "last_processing_latency_ms": self.last_processing_latency_ms,
            "last_error": self.last_error,
            "schema_drift_detected": self.schema_drift_detected,
            "auth_expired": self.auth_expired,
            "emergency_stop": self.orchestrator.emergency_stop_active,
            "circuit_breaker": self.breaker.snapshot(),
            "catalogue_counts": {
                "venues": len(self.venues),
                "movies": len(self.movies),
                "now_showing": sum(1 for m in self.movies if m.is_now_showing),
                "upcoming": sum(1 for m in self.movies if m.is_upcoming),
                "shows": len(self.shows),
                "visibility_horizon_days": self.visibility_horizon_days,
            },
            "detected_releases": self.detected_releases[:20],
        }
