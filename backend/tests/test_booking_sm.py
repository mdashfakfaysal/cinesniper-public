"""Tests for persistent booking state machine, idempotency, spending caps, and reconciliation."""
import asyncio
from pathlib import Path

import pytest

from app.config import Settings
from app.database import Database
from app.models import BookingMode, BookingState, WatchlistCreate
from booking.orchestrator import BookingOrchestrator, InvalidStateTransitionError
from providers.dry_run import DryRunProvider

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "star_cineplex_sample.json"


def _setup(tmp_path: Path, **setting_overrides):
    db = Database(tmp_path / "test.db")
    provider = DryRunProvider(FIXTURE)
    settings = Settings(db_path=str(tmp_path / "test.db"), provider="dry_run", **setting_overrides)
    orch = BookingOrchestrator(db, provider, settings)
    return db, provider, orch


async def test_mode_a_and_b_and_idempotency(tmp_path: Path):
    db, provider, orch = _setup(tmp_path)
    venues = await provider.fetch_venues()
    movies = await provider.fetch_movies()
    shows, _, _, _ = await provider.fetch_shows()

    # Mode A: Instant Alert stops at BOOKING_PREPARED
    wl_a = db.create_watchlist(
        WatchlistCreate(movie_title="Avengers: Doomsday", booking_mode=BookingMode.INSTANT_ALERT, max_total_budget_bdt=1500)
    )
    rec_a = await orch.process_matched_showtime(wl_a, movies[0], venues[0], shows[0])
    assert rec_a is not None
    assert rec_a.state == BookingState.BOOKING_PREPARED
    assert rec_a.is_simulated is True

    # Mode B: Assisted Booking transitions to AWAITING_AUTHORIZATION and deduplicates concurrent attempts
    wl_b = db.create_watchlist(
        WatchlistCreate(movie_title="Avengers: Doomsday", booking_mode=BookingMode.ASSISTED_BOOKING, max_total_budget_bdt=1500)
    )
    r1, r2 = await asyncio.gather(
        orch.process_matched_showtime(wl_b, movies[0], venues[0], shows[0]),
        orch.process_matched_showtime(wl_b, movies[0], venues[0], shows[0]),
    )
    assert r1 is not None and r2 is not None
    assert r1.id == r2.id
    assert r1.state == BookingState.AWAITING_AUTHORIZATION
    assert len(db.list_bookings()) == 2

    # Second show for same watchlist MUST be blocked by 1-booking-per-watchlist guardrail
    r_dup_show = await orch.process_matched_showtime(wl_b, movies[0], venues[1], shows[1])
    assert r_dup_show is None
    assert len(db.list_bookings()) == 2
    db.close()


async def test_uncertain_match_blocks_auto_purchase(tmp_path: Path):
    db, provider, orch = _setup(tmp_path, allow_live_purchases=True)
    venues = await provider.fetch_venues()
    movies = await provider.fetch_movies()
    shows, _, _, _ = await provider.fetch_shows()

    wl = db.create_watchlist(
        WatchlistCreate(
            movie_title="Avengers",
            booking_mode=BookingMode.AUTO_PURCHASE,
            auto_purchase_opt_in=True,
            max_total_budget_bdt=1500,
        )
    )
    rec = await orch.process_matched_showtime(wl, movies[0], venues[0], shows[0], match_is_certain=False)
    assert rec is not None
    assert rec.mode == BookingMode.INSTANT_ALERT
    assert rec.state == BookingState.BOOKING_PREPARED
    db.close()


async def test_emergency_stop_and_illegal_transitions_and_reconciliation(tmp_path: Path):
    db, provider, orch = _setup(tmp_path)
    venues = await provider.fetch_venues()
    movies = await provider.fetch_movies()
    shows, _, _, _ = await provider.fetch_shows()

    wl = db.create_watchlist(WatchlistCreate(movie_title="Avengers: Doomsday", max_total_budget_bdt=1500))
    orch.trigger_emergency_stop("tester")
    assert await orch.process_matched_showtime(wl, movies[0], venues[0], shows[0]) is None

    orch.clear_emergency_stop("tester")
    rec = await orch.process_matched_showtime(wl, movies[0], venues[0], shows[0])
    assert rec is not None and rec.state == BookingState.AWAITING_AUTHORIZATION

    # Simulated booking must NEVER be marked as a confirmed live purchase
    with pytest.raises(ValueError):
        orch.confirm_external_booking(rec.id, "SC-REAL-123")

    # Test Payment Pending -> Confirmation Pending -> Reconciled Confirmed
    rec_pay = orch.transition(rec, BookingState.PAYMENT_PENDING, note="Payment started")
    rec_ambig = orch.reconcile_uncertain_booking(rec_pay.id, provider_confirmed=None)
    assert rec_ambig.state == BookingState.CONFIRMATION_PENDING

    rec_confirmed = orch.reconcile_uncertain_booking(rec_ambig.id, provider_confirmed=True, reference="SC-998877")
    assert rec_confirmed.state == BookingState.BOOKING_CONFIRMED
    assert rec_confirmed.provider_reference == "SC-998877"

    # Terminal state cannot transition again
    with pytest.raises(InvalidStateTransitionError):
        orch.transition(rec_confirmed, BookingState.CANCELLED)
    db.close()
