"""FastAPI application and CineSniper runtime coordinator."""
from __future__ import annotations

import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import psutil
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import REPO_ROOT, Settings, load_settings
from app.currency import bdt_to_paisa
from app.database import Database
from app.instance_lock import SingleInstanceLock
from app.models import (
    BookingMode,
    BookingRecord,
    SeatPreferences,
    Showtime,
    WatchlistCreate,
    WatchlistRecord,
    WatchlistStatus,
    WatchlistUpdate,
)
from booking.orchestrator import BookingOrchestrator, InvalidStateTransitionError
from monitoring.engine import MonitoringEngine
from notifications.dispatcher import NotificationDispatcher
from notifications.telegram_bot import TelegramControlBot
from providers.base import CinemaProvider
from providers.dry_run import DryRunProvider
from providers.star_cineplex import StarCineplexProvider
from seats.engine import recommend_seats
from security.credentials import get_secret, set_secret
from security.rate_limit import UpstreamRateLimit
from security.redaction import configure_logging

logger = logging.getLogger("cinesniper.api")


def build_provider(settings: Settings) -> CinemaProvider:
    if settings.provider == "dry_run":
        return DryRunProvider(REPO_ROOT / "fixtures" / "star_cineplex_sample.json")
    return StarCineplexProvider(settings)


class CineSniperRuntime:
    """Owns all live backend services with clean startup/shutdown lifecycle."""

    def __init__(self, settings: Settings, provider: CinemaProvider | None = None, acquire_lock: bool = True) -> None:
        self.settings = settings
        configure_logging(settings.resolved_log_dir)
        self.lock = SingleInstanceLock(settings.resolved_db_path.parent / "cinesniper.lock") if acquire_lock else None
        self.db = Database(settings.resolved_db_path)
        self.provider = provider or build_provider(settings)
        self.orchestrator = BookingOrchestrator(self.db, self.provider, settings)

        tg_token = settings.telegram_bot_token or get_secret("telegram_bot_token")
        self.telegram = TelegramControlBot(
            bot_token=tg_token,
            allowed_user_ids=settings.allowed_telegram_ids,
            db=self.db,
            get_runtime_snapshot=self._telegram_snapshot,
            on_start_monitor=lambda: self.monitor.start(),
            on_stop_monitor=lambda: self.monitor.stop(),
            on_emergency_stop=self.orchestrator.trigger_emergency_stop,
            on_cancel_booking=self.orchestrator.cancel_booking,
        )
        self.dispatcher = NotificationDispatcher(self.db, settings, self.telegram)
        self.monitor = MonitoringEngine(
            db=self.db,
            provider=self.provider,
            orchestrator=self.orchestrator,
            settings=settings,
            on_booking_ready=self.dispatcher.notify_booking,
        )

    def _telegram_snapshot(self) -> dict[str, Any]:
        snap = self.monitor.status_snapshot()
        snap["movies_preview"] = [
            {"title": m.title, "is_now_showing": m.is_now_showing, "local_release_date": m.local_release_date}
            for m in self.monitor.movies
        ]
        return snap

    async def switch_provider(self, mode: str) -> None:
        was_running = self.monitor.is_running
        if was_running:
            await self.monitor.stop()
        await self.provider.close()
        self.settings.provider = "dry_run" if mode == "dry_run" else "live"
        self.provider = build_provider(self.settings)
        self.orchestrator.provider = self.provider
        self.monitor.provider = self.provider
        self.monitor.venues = []
        self.monitor.movies = []
        self.monitor.shows = []
        self.monitor._last_shows_hash = None
        self.monitor._last_etag = None
        await self.monitor.poll_once(force_evaluate=False)
        if was_running:
            self.monitor.start()

    async def startup(self) -> None:
        if self.lock:
            self.lock.acquire()
        if self.settings.auto_start_monitor:
            self.monitor.start()
        if self.telegram.enabled:
            self.telegram.start()

    async def shutdown(self) -> None:
        await self.monitor.stop()
        await self.telegram.stop()
        await self.provider.close()
        self.db.close()
        if self.lock:
            self.lock.release()


class ConfirmBookingRequest(BaseModel):
    provider_reference: str


class ReconcileRequest(BaseModel):
    provider_confirmed: bool | None = None
    provider_reference: str | None = None


class SeatEvaluateRequest(BaseModel):
    show_id: str
    preferences: SeatPreferences = SeatPreferences()


class SettingsPatchRequest(BaseModel):
    poll_interval_seconds: int | None = None
    release_poll_interval_seconds: int | None = None
    daily_spend_limit_bdt: int | None = None
    max_tickets_per_booking: int | None = None
    default_booking_mode: BookingMode | None = None
    desktop_notifications: bool | None = None
    provider: str | None = None
    telegram_bot_token: str | None = None
    telegram_allowed_user_ids: str | None = None


class InjectDryRunShowRequest(BaseModel):
    movie_id: str = "sim-movie-doomsday"
    venue_id: str = "ec41bb92-83ea-4eeb-939f-67b1c6ab51bd"
    date: str = "2026-12-18"
    time: str = "20:15"
    format: str = "2D"


def create_app(
    settings: Settings | None = None,
    provider: CinemaProvider | None = None,
    acquire_lock: bool = False,
) -> FastAPI:
    cfg = settings or load_settings()
    runtime = CineSniperRuntime(cfg, provider=provider, acquire_lock=acquire_lock)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await runtime.startup()
        try:
            yield
        finally:
            await runtime.shutdown()

    app = FastAPI(
        title="CineSniper API",
        version="1.0.0",
        description="Autonomous STAR Cineplex Bangladesh Ticket Monitoring & Acquisition Engine",
        lifespan=lifespan,
    )
    app.state.runtime = runtime

    @app.middleware("http")
    async def protect_api(request: Request, call_next):
        path = request.scope["path"]
        root_path = request.scope.get("root_path", "")
        if root_path and path.startswith(f"{root_path}/"):
            path = path.removeprefix(root_path)
        if path != "/api" and not path.startswith("/api/"):
            return await call_next(request)

        cache_headers = {"Cache-Control": "no-store"}
        expected = runtime.settings.api_token.strip()
        if expected:
            scheme, _, supplied = request.headers.get("Authorization", "").partition(" ")
            supplied = supplied.strip()
            has_bearer = scheme.lower() == "bearer" and bool(supplied)
            if not has_bearer or not secrets.compare_digest(supplied.encode(), expected.encode()):
                if request.method == "GET" and path == "/api/health":
                    return JSONResponse({"status": "ok"}, headers=cache_headers)
                if not has_bearer:
                    return JSONResponse(
                        {"detail": "Missing Bearer token"},
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        headers={**cache_headers, "WWW-Authenticate": "Bearer"},
                    )
                return JSONResponse(
                    {"detail": "Invalid API token"},
                    status_code=status.HTTP_403_FORBIDDEN,
                    headers=cache_headers,
                )

        response = await call_next(request)
        response.headers.update(cache_headers)
        return response

    # Keep CORS outermost so browser preflight is handled before authentication.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://127.0.0.1:8420", "http://localhost:8420"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    # Both seat routes consume the same upstream resource. The single API token
    # shares one budget across browsers and proxies, with no caller-controlled keys.
    seat_rate_limit = UpstreamRateLimit(burst=6, refill_seconds=2)
    poll_rate_limit = UpstreamRateLimit(burst=1, refill_seconds=15)

    # ------------------------------------------------------------------ Health & Status
    @app.get("/api/health")
    async def get_health() -> dict[str, Any]:
        proc = psutil.Process(os.getpid())
        mem_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
        cpu_pct = proc.cpu_percent(interval=None)
        return {
            "status": "ok",
            "timezone": runtime.settings.timezone,
            "memory_mb": mem_mb,
            "cpu_percent": cpu_pct,
            "monitor": runtime.monitor.status_snapshot(),
            "telegram_enabled": runtime.telegram.enabled,
        }

    @app.post("/api/monitor/start")
    async def start_monitor() -> dict[str, Any]:
        runtime.monitor.start()
        return {"running": runtime.monitor.is_running}

    @app.post("/api/monitor/stop")
    async def stop_monitor() -> dict[str, Any]:
        await runtime.monitor.stop()
        return {"running": runtime.monitor.is_running}

    @app.post("/api/monitor/poll", dependencies=[Depends(poll_rate_limit)])
    async def trigger_poll(force_evaluate: bool = True) -> dict[str, Any]:
        return await runtime.monitor.poll_once(force_evaluate=force_evaluate)

    @app.post("/api/emergency-stop")
    async def activate_emergency_stop() -> dict[str, Any]:
        runtime.orchestrator.trigger_emergency_stop("dashboard")
        await runtime.monitor.stop()
        return {"emergency_stop": True, "monitor_running": False}

    @app.post("/api/emergency-stop/clear")
    async def clear_emergency_stop() -> dict[str, Any]:
        runtime.orchestrator.clear_emergency_stop("dashboard")
        return {"emergency_stop": False}

    # ------------------------------------------------------------------ Catalogue & Movies
    @app.get("/api/venues")
    async def list_venues() -> list[dict[str, Any]]:
        if not runtime.monitor.venues:
            await runtime.monitor.refresh_catalogue(force=True)
        return [v.model_dump() for v in runtime.monitor.venues]

    @app.get("/api/movies")
    async def list_movies(
        status_filter: str | None = Query(default=None, alias="status"),
        q: str | None = Query(default=None),
    ) -> list[dict[str, Any]]:
        if not runtime.monitor.movies:
            await runtime.monitor.refresh_catalogue(force=True)
        movies = runtime.monitor.movies
        if status_filter == "now_showing":
            movies = [m for m in movies if m.is_now_showing]
        elif status_filter == "upcoming":
            movies = [m for m in movies if m.is_upcoming]
        if q:
            ql = q.strip().lower()
            movies = [m for m in movies if ql in m.title.lower() or ql in m.slug.lower()]
        return [m.model_dump() for m in movies]

    @app.get("/api/shows")
    async def list_shows(
        movie_id: str | None = None,
        venue_id: str | None = None,
        date: str | None = None,
    ) -> list[dict[str, Any]]:
        if not runtime.monitor.shows:
            await runtime.monitor.poll_once(force_evaluate=False)
        shows = runtime.monitor.shows
        if movie_id:
            shows = [s for s in shows if s.movie_id == movie_id]
        if venue_id:
            shows = [s for s in shows if s.venue_id == venue_id]
        if date:
            shows = [s for s in shows if s.date == date]
        return [s.model_dump() for s in shows]

    # ------------------------------------------------------------------ Seat Intelligence
    @app.get("/api/shows/{show_id}/seats", dependencies=[Depends(seat_rate_limit)])
    async def get_show_seats(
        show_id: str,
        ticket_count: int = Query(default=2, ge=1, le=10),
        max_budget_bdt: int | None = Query(default=None, ge=100),
        category: str | None = None,
        require_adjacent: bool = True,
    ) -> dict[str, Any]:
        show = next((s for s in runtime.monitor.shows if s.id == show_id), None)
        pricing_hint = {p.category.lower(): p.price_paisa for p in show.pricing} if show else None
        seat_map = await runtime.provider.fetch_seat_map(show_id, pricing_hint=pricing_hint)
        prefs = SeatPreferences(
            ticket_count=ticket_count,
            max_total_budget_paisa=bdt_to_paisa(max_budget_bdt) if max_budget_bdt else None,
            preferred_categories=[category] if category else [],
            require_adjacent=require_adjacent,
        )
        recs = recommend_seats(seat_map, prefs, max_results=5)
        return {
            "seat_map": seat_map.model_dump(),
            "recommendations": [r.model_dump() for r in recs],
            "checkout_url": runtime.provider.build_checkout_url(show_id),
        }

    @app.post("/api/seats/evaluate", dependencies=[Depends(seat_rate_limit)])
    async def evaluate_seats(req: SeatEvaluateRequest) -> dict[str, Any]:
        show = next((s for s in runtime.monitor.shows if s.id == req.show_id), None)
        pricing_hint = {p.category.lower(): p.price_paisa for p in show.pricing} if show else None
        seat_map = await runtime.provider.fetch_seat_map(req.show_id, pricing_hint=pricing_hint)
        recs = recommend_seats(seat_map, req.preferences, max_results=5)
        return {
            "seat_map": seat_map.model_dump(),
            "recommendations": [r.model_dump() for r in recs],
            "checkout_url": runtime.provider.build_checkout_url(req.show_id),
        }

    # ------------------------------------------------------------------ Watchlists
    @app.get("/api/watchlists")
    async def get_watchlists(status_filter: WatchlistStatus | None = Query(default=None, alias="status")) -> list[WatchlistRecord]:
        return runtime.db.list_watchlists(status=status_filter)

    @app.post("/api/watchlists", status_code=201)
    async def create_watchlist(payload: WatchlistCreate) -> WatchlistRecord:
        rec = runtime.db.create_watchlist(payload)
        runtime.db.log_audit("dashboard", "watchlist_created", rec.id, {"movie": rec.movie_title})
        return rec

    @app.patch("/api/watchlists/{watchlist_id}")
    async def update_watchlist(watchlist_id: str, payload: WatchlistUpdate) -> WatchlistRecord:
        rec = runtime.db.update_watchlist(watchlist_id, payload)
        if not rec:
            raise HTTPException(status_code=404, detail="Watchlist not found")
        runtime.db.log_audit("dashboard", "watchlist_updated", watchlist_id, payload.model_dump(exclude_unset=True))
        return rec

    @app.delete("/api/watchlists/{watchlist_id}")
    async def delete_watchlist(watchlist_id: str) -> dict[str, bool]:
        ok = runtime.db.delete_watchlist(watchlist_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Watchlist not found")
        runtime.db.log_audit("dashboard", "watchlist_deleted", watchlist_id, {})
        return {"deleted": True}

    # ------------------------------------------------------------------ Bookings
    @app.get("/api/bookings")
    async def list_bookings(limit: int = Query(default=100, ge=1, le=500)) -> list[BookingRecord]:
        return runtime.db.list_bookings(limit=limit)

    @app.post("/api/bookings/{booking_id}/cancel")
    async def cancel_booking(booking_id: str) -> BookingRecord:
        rec = runtime.orchestrator.cancel_booking(booking_id, "dashboard")
        if not rec:
            raise HTTPException(status_code=404, detail="Booking not found")
        return rec

    @app.post("/api/bookings/{booking_id}/confirm")
    async def confirm_booking(booking_id: str, payload: ConfirmBookingRequest) -> BookingRecord:
        try:
            return runtime.orchestrator.confirm_external_booking(booking_id, payload.provider_reference, "dashboard")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, InvalidStateTransitionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/bookings/{booking_id}/reconcile")
    async def reconcile_booking(booking_id: str, payload: ReconcileRequest) -> BookingRecord:
        try:
            return runtime.orchestrator.reconcile_uncertain_booking(
                booking_id, payload.provider_confirmed, payload.provider_reference
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except InvalidStateTransitionError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ------------------------------------------------------------------ Analytics, Activity, Settings
    @app.get("/api/analytics")
    async def get_analytics() -> dict[str, Any]:
        proc = psutil.Process(os.getpid())
        return {
            "summary": runtime.db.get_analytics_summary(),
            "monitor": runtime.monitor.status_snapshot(),
            "notifications": runtime.db.list_notifications(limit=30),
            "audit_logs": runtime.db.list_audit_logs(limit=40),
            "resources": {
                "memory_rss_mb": round(proc.memory_info().rss / (1024 * 1024), 2),
                "cpu_percent": proc.cpu_percent(interval=None),
                "threads": proc.num_threads(),
            },
        }

    @app.get("/api/settings")
    async def get_settings() -> dict[str, Any]:
        return {
            "provider": runtime.settings.provider,
            "timezone": runtime.settings.timezone,
            "poll_interval_seconds": runtime.settings.poll_interval_seconds,
            "release_poll_interval_seconds": runtime.settings.release_poll_interval_seconds,
            "daily_spend_limit_bdt": runtime.settings.daily_spend_limit_bdt,
            "max_tickets_per_booking": runtime.settings.max_tickets_per_booking,
            "default_booking_mode": runtime.settings.default_booking_mode,
            "allow_live_purchases": runtime.settings.allow_live_purchases,
            "desktop_notifications": runtime.settings.desktop_notifications,
            "telegram_configured": bool(runtime.telegram.bot_token),
            "telegram_enabled": runtime.telegram.enabled,
            "telegram_allowed_user_ids": sorted(runtime.telegram.allowed_user_ids),
            "emergency_stop": runtime.orchestrator.emergency_stop_active,
            "capabilities": runtime.provider.capabilities().model_dump(),
        }

    @app.patch("/api/settings")
    async def patch_settings(payload: SettingsPatchRequest) -> dict[str, Any]:
        if payload.poll_interval_seconds is not None:
            runtime.settings.poll_interval_seconds = max(15, min(3600, payload.poll_interval_seconds))
        if payload.release_poll_interval_seconds is not None:
            runtime.settings.release_poll_interval_seconds = max(15, min(600, payload.release_poll_interval_seconds))
        if payload.daily_spend_limit_bdt is not None:
            runtime.settings.daily_spend_limit_bdt = max(0, min(100000, payload.daily_spend_limit_bdt))
        if payload.max_tickets_per_booking is not None:
            runtime.settings.max_tickets_per_booking = max(1, min(10, payload.max_tickets_per_booking))
        if payload.default_booking_mode is not None:
            runtime.settings.default_booking_mode = payload.default_booking_mode.value
        if payload.desktop_notifications is not None:
            runtime.settings.desktop_notifications = payload.desktop_notifications
        if payload.telegram_bot_token is not None:
            set_secret("telegram_bot_token", payload.telegram_bot_token.strip())
            runtime.telegram.bot_token = payload.telegram_bot_token.strip()
        if payload.telegram_allowed_user_ids is not None:
            runtime.settings.telegram_allowed_user_ids = payload.telegram_allowed_user_ids
            runtime.telegram.allowed_user_ids = runtime.settings.allowed_telegram_ids
        if payload.provider in {"live", "dry_run"} and payload.provider != runtime.settings.provider:
            await runtime.switch_provider(payload.provider)
        runtime.db.log_audit("dashboard", "settings_updated", None, payload.model_dump(exclude={"telegram_bot_token"}, exclude_none=True))
        return await get_settings()

    @app.post("/api/dry-run/inject-release")
    async def inject_dry_run_release(req: InjectDryRunShowRequest) -> dict[str, Any]:
        if not isinstance(runtime.provider, DryRunProvider):
            raise HTTPException(status_code=400, detail="Switch provider to 'dry_run' before injecting simulated releases")
        from app.models import PriceTier

        new_show = Showtime(
            id=f"sim-drop-{secrets.token_hex(4)}",
            movie_id=req.movie_id,
            venue_id=req.venue_id,
            date=req.date,
            time=req.time,
            format=req.format,
            total_seats=80,
            available_seats=68,
            pricing=[PriceTier(category="regular", price_paisa=40000), PriceTier(category="premium", price_paisa=60000)],
            min_price_paisa=40000,
            max_price_paisa=60000,
            is_simulated=True,
        )
        runtime.provider.inject_release(new_show)
        poll_res = await runtime.monitor.poll_once(force_evaluate=True)
        return {"injected_show_id": new_show.id, "is_simulated": True, "poll_result": poll_res}

    # Serve built frontend SPA when available
    dist_dir = REPO_ROOT / "frontend" / "dist"
    if dist_dir.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            index_file = dist_dir / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file))
            raise HTTPException(status_code=404, detail="Dashboard build not found")

    return app


app = create_app(acquire_lock=False)


if __name__ == "__main__":
    import uvicorn

    cfg = load_settings()
    uvicorn.run(
        create_app(settings=cfg, acquire_lock=True),
        host=cfg.host,
        port=cfg.port,
        log_level="info",
    )
