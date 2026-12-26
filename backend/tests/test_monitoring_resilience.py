"""Tests for monitoring engine, circuit breaker, resilience, persistence, and single-instance lock."""
from pathlib import Path

import pytest

from app.config import Settings
from app.database import Database
from app.instance_lock import InstanceLockError, SingleInstanceLock
from app.models import BookingMode, PriceTier, Showtime, WatchlistCreate
from booking.orchestrator import BookingOrchestrator
from monitoring.circuit_breaker import CircuitBreaker, CircuitState
from monitoring.engine import MonitoringEngine
from notifications.dispatcher import NotificationDispatcher
from providers.base import ProviderAuthExpiredError, ProviderSchemaDriftError, ProviderTransientError
from providers.dry_run import DryRunProvider

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "star_cineplex_sample.json"


def test_circuit_breaker_lifecycle_and_retry_after():
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout_seconds=60.0)
    t = 1000.0
    assert cb.allow_request(now=t) is True

    d1 = cb.record_failure(retry_after_seconds=25.0, now=t)
    assert d1 == 25.0
    assert cb.allow_request(now=t + 10.0) is False
    assert cb.allow_request(now=t + 26.0) is True

    cb.record_failure(now=t + 30.0)
    cb.record_failure(now=t + 40.0)
    assert cb.state == CircuitState.OPEN
    assert cb.allow_request(now=t + 50.0) is False

    # After recovery timeout -> HALF_OPEN -> success -> CLOSED
    assert cb.allow_request(now=t + 400.0) is True
    assert cb.state == CircuitState.HALF_OPEN
    cb.record_success()
    assert cb.state == CircuitState.CLOSED
    assert cb.consecutive_failures == 0


@pytest.mark.usefixtures("sample_show_clock")
async def test_monitoring_detection_dedup_and_restart_recovery(tmp_path: Path):
    db_path = tmp_path / "resilience.db"
    db = Database(db_path)
    provider = DryRunProvider(FIXTURE)
    settings = Settings(db_path=str(db_path), provider="dry_run", desktop_notifications=False)
    orch = BookingOrchestrator(db, provider, settings)
    dispatcher = NotificationDispatcher(db, settings)
    monitor = MonitoringEngine(db, provider, orch, settings, on_booking_ready=dispatcher.notify_booking)

    db.create_watchlist(
        WatchlistCreate(
            movie_title="Avengers: Doomsday",
            preferred_branches=["Finlay Square"],
            ticket_count=2,
            max_total_budget_bdt=1500,
            booking_mode=BookingMode.ASSISTED_BOOKING,
        )
    )

    # First poll discovers show and prepares booking + sends 1 deduplicated notification
    res1 = await monitor.poll_once()
    assert res1["status"] == "ok"
    assert res1["bookings_triggered"] == 1
    assert len(db.list_notifications()) == 1

    # Second poll sees identical SHA-256 hash -> zero duplicate notifications or bookings
    res2 = await monitor.poll_once()
    assert res2["unchanged"] is True
    assert res2["bookings_triggered"] == 0
    assert len(db.list_notifications()) == 1
    db.close()

    # Simulate process restart: state & hash persist across new Database instance
    db2 = Database(db_path)
    assert len(db2.list_watchlists()) == 1
    assert len(db2.list_bookings()) == 1
    assert db2.kv_get("last_shows_hash") is not None
    db2.close()


async def test_monitoring_handles_schema_drift_auth_expiry_and_outage(tmp_path: Path):
    db = Database(tmp_path / "err.db")
    provider = DryRunProvider(FIXTURE)
    settings = Settings(db_path=str(tmp_path / "err.db"), provider="dry_run")
    orch = BookingOrchestrator(db, provider, settings)
    monitor = MonitoringEngine(db, provider, orch, settings)

    async def fail_drift(*_a, **_kw):
        raise ProviderSchemaDriftError("layout changed")

    provider.fetch_shows = fail_drift  # type: ignore[method-assign]
    r_drift = await monitor.poll_once()
    assert r_drift["status"] == "schema_drift"
    assert monitor.schema_drift_detected is True

    monitor.breaker.record_success()

    async def fail_auth(*_a, **_kw):
        raise ProviderAuthExpiredError("401 expired")

    provider.fetch_shows = fail_auth  # type: ignore[method-assign]
    r_auth = await monitor.poll_once()
    assert r_auth["status"] == "auth_expired"
    assert monitor.auth_expired is True

    monitor.breaker.record_success()

    async def fail_net(*_a, **_kw):
        raise ProviderTransientError("internet down", retry_after_seconds=30.0)

    provider.fetch_shows = fail_net  # type: ignore[method-assign]
    r_net = await monitor.poll_once()
    assert r_net["status"] == "transient_error" and r_net["backoff_s"] == 30.0
    db.close()


def test_single_instance_lock_prevents_duplicate_daemon(tmp_path: Path):
    lock_path = tmp_path / "cinesniper.lock"
    l1 = SingleInstanceLock(lock_path)
    l2 = SingleInstanceLock(lock_path)
    l1.acquire()
    try:
        with pytest.raises(InstanceLockError):
            l2.acquire()
    finally:
        l1.release()
    # After release, second instance can acquire cleanly
    l2.acquire()
    l2.release()
