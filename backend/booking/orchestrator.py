"""Persistent booking state machine with idempotency, spending guardrails, and reconciliation."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from datetime import datetime, timezone

from app.config import Settings
from app.currency import bdt_to_paisa, format_bdt
from app.database import Database
from app.models import (
    BookingMode,
    BookingRecord,
    BookingState,
    Movie,
    SeatPreferences,
    Showtime,
    Venue,
    WatchlistRecord,
)
from providers.base import CinemaProvider
from seats.engine import recommend_seats, revalidate_selection

logger = logging.getLogger("cinesniper.booking")

# Strict finite state machine transition table
ALLOWED_TRANSITIONS: dict[BookingState, set[BookingState]] = {
    BookingState.WATCHING: {BookingState.MOVIE_DISCOVERED, BookingState.CANCELLED, BookingState.EXPIRED},
    BookingState.MOVIE_DISCOVERED: {BookingState.SHOWTIME_AVAILABLE, BookingState.CANCELLED, BookingState.EXPIRED},
    BookingState.SHOWTIME_AVAILABLE: {BookingState.SHOWTIME_MATCHED, BookingState.FAILED_RECOVERABLE, BookingState.CANCELLED},
    BookingState.SHOWTIME_MATCHED: {BookingState.SEATS_EVALUATED, BookingState.FAILED_RECOVERABLE, BookingState.FAILED_TERMINAL, BookingState.CANCELLED},
    BookingState.SEATS_EVALUATED: {BookingState.BOOKING_PREPARED, BookingState.FAILED_RECOVERABLE, BookingState.FAILED_TERMINAL, BookingState.CANCELLED},
    BookingState.BOOKING_PREPARED: {
        BookingState.SEATS_RESERVED,
        BookingState.AWAITING_AUTHORIZATION,
        BookingState.FAILED_RECOVERABLE,
        BookingState.FAILED_TERMINAL,
        BookingState.CANCELLED,
        BookingState.EXPIRED,
    },
    BookingState.SEATS_RESERVED: {
        BookingState.AWAITING_AUTHORIZATION,
        BookingState.PAYMENT_PENDING,
        BookingState.EXPIRED,
        BookingState.CANCELLED,
        BookingState.FAILED_RECOVERABLE,
    },
    BookingState.AWAITING_AUTHORIZATION: {
        BookingState.PAYMENT_PENDING,
        BookingState.BOOKING_CONFIRMED,
        BookingState.CANCELLED,
        BookingState.EXPIRED,
        BookingState.FAILED_TERMINAL,
    },
    BookingState.PAYMENT_PENDING: {
        BookingState.CONFIRMATION_PENDING,
        BookingState.BOOKING_CONFIRMED,
        BookingState.FAILED_RECOVERABLE,
        BookingState.FAILED_TERMINAL,
        BookingState.EXPIRED,
    },
    BookingState.CONFIRMATION_PENDING: {
        BookingState.BOOKING_CONFIRMED,
        BookingState.FAILED_TERMINAL,
        BookingState.EXPIRED,
    },
    BookingState.FAILED_RECOVERABLE: {
        BookingState.SEATS_EVALUATED,
        BookingState.BOOKING_PREPARED,
        BookingState.CANCELLED,
        BookingState.EXPIRED,
    },
    BookingState.BOOKING_CONFIRMED: set(),
    BookingState.FAILED_TERMINAL: set(),
    BookingState.CANCELLED: set(),
    BookingState.EXPIRED: set(),
}


class InvalidStateTransitionError(ValueError):
    """Raised on any illegal state transition."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_idempotency_key(watchlist_id: str | None, show_id: str, mode: BookingMode) -> str:
    raw = f"{watchlist_id or 'manual'}:{show_id}:{mode.value}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class BookingOrchestrator:
    """Coordinates Modes A, B, and C with strict financial and idempotency guarantees."""

    def __init__(self, db: Database, provider: CinemaProvider, settings: Settings) -> None:
        self.db = db
        self.provider = provider
        self.settings = settings
        self._locks: dict[str, asyncio.Lock] = {}
        self._emergency_stop = bool(db.kv_get("emergency_stop", False))

    @property
    def emergency_stop_active(self) -> bool:
        return self._emergency_stop

    def trigger_emergency_stop(self, actor: str = "user") -> None:
        self._emergency_stop = True
        self.db.kv_set("emergency_stop", True)
        self.db.log_audit(actor, "emergency_stop_activated", None, {})
        logger.warning("EMERGENCY STOP activated by %s", actor)

    def clear_emergency_stop(self, actor: str = "user") -> None:
        self._emergency_stop = False
        self.db.kv_set("emergency_stop", False)
        self.db.log_audit(actor, "emergency_stop_cleared", None, {})
        logger.info("Emergency stop cleared by %s", actor)

    def _get_lock(self, key: str) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    def transition(
        self,
        record: BookingRecord,
        new_state: BookingState,
        note: str = "",
        failure_reason: str | None = None,
        provider_reference: str | None = None,
    ) -> BookingRecord:
        if new_state not in ALLOWED_TRANSITIONS[record.state]:
            raise InvalidStateTransitionError(
                f"Illegal booking state transition: {record.state.value} -> {new_state.value}"
            )
        now = _utc_now()
        history = list(record.state_history)
        history.append({"from": record.state.value, "to": new_state.value, "at": now, "note": note})
        updated = record.model_copy(
            update={
                "state": new_state,
                "failure_reason": failure_reason if failure_reason is not None else record.failure_reason,
                "provider_reference": provider_reference if provider_reference is not None else record.provider_reference,
                "state_history": history,
                "updated_at": now,
            }
        )
        self.db.upsert_booking(updated)
        return updated

    def _build_seat_prefs(self, watchlist: WatchlistRecord) -> SeatPreferences:
        return SeatPreferences(
            ticket_count=min(watchlist.ticket_count, self.settings.max_tickets_per_booking),
            max_total_budget_paisa=bdt_to_paisa(watchlist.max_total_budget_bdt),
            preferred_categories=[watchlist.preferred_seat_category] if watchlist.preferred_seat_category else [],
            preferred_rows=list(watchlist.preferred_rows),
            prohibited_rows=list(watchlist.prohibited_rows),
            preferred_seats=list(watchlist.preferred_seats),
            require_adjacent=watchlist.require_adjacent,
            allow_alternatives=watchlist.allow_alternative_seats,
        )

    async def process_matched_showtime(
        self,
        watchlist: WatchlistRecord,
        movie: Movie,
        venue: Venue,
        show: Showtime,
        match_is_certain: bool = True,
    ) -> BookingRecord | None:
        """Execute deterministic booking workflow for a matched showtime."""
        if self._emergency_stop:
            logger.warning("Skipping booking workflow for watchlist %s: emergency stop active", watchlist.id)
            return None

        # Safety Rule: Never allow uncertain movie matching to trigger automatic purchase
        effective_mode = watchlist.booking_mode
        if not match_is_certain and effective_mode == BookingMode.AUTO_PURCHASE:
            logger.warning(
                "Downgrading watchlist %s from AUTO_PURCHASE to INSTANT_ALERT due to uncertain title match",
                watchlist.id,
            )
            effective_mode = BookingMode.INSTANT_ALERT

        idem_key = make_idempotency_key(watchlist.id, show.id, effective_mode)
        lock_key = f"wl:{watchlist.id}"
        async with self._get_lock(lock_key):
            existing = self.db.get_booking_by_idempotency(idem_key)
            if existing is not None:
                return existing

            # Safety Rule: One completed/active purchase per watchlist by default (checked atomically under lock)
            if effective_mode != BookingMode.INSTANT_ALERT and self.db.has_completed_booking_for_watchlist(watchlist.id):
                logger.info("Watchlist %s already has an active/completed booking; skipping duplicate", watchlist.id)
                return None

            caps = self.provider.capabilities()
            now = _utc_now()
            pricing_hint = {p.category.lower(): p.price_paisa for p in show.pricing}
            seat_map = await self.provider.fetch_seat_map(show.id, pricing_hint=pricing_hint)

            prefs = self._build_seat_prefs(watchlist)
            recs = recommend_seats(seat_map, prefs, max_results=5)

            record = BookingRecord(
                id=str(uuid.uuid4()),
                idempotency_key=idem_key,
                watchlist_id=watchlist.id,
                provider_id=caps.provider_id,
                mode=effective_mode,
                state=BookingState.SHOWTIME_MATCHED,
                movie_id=movie.id,
                movie_title=movie.title,
                venue_id=venue.id,
                venue_name=venue.name,
                show_id=show.id,
                show_date=show.date,
                show_time=show.time,
                show_format=show.format,
                checkout_url=self.provider.build_checkout_url(show.id),
                is_simulated=caps.is_simulated or show.is_simulated,
                state_history=[{"from": "SHOWTIME_AVAILABLE", "to": "SHOWTIME_MATCHED", "at": now, "note": "Matched showtime"}],
                created_at=now,
                updated_at=now,
            )
            self.db.upsert_booking(record)

            if not recs:
                return self.transition(
                    record,
                    BookingState.FAILED_RECOVERABLE,
                    note="No seats matched constraints/budget",
                    failure_reason="No available seats satisfy adjacency, row, category, and BDT budget constraints",
                )

            best = recs[0]
            record = record.model_copy(
                update={
                    "seat_labels": best.seat_labels,
                    "seat_category": best.category,
                    "ticket_count": len(best.seats),
                    "total_price_paisa": best.total_price_paisa,
                    "total_price_display": format_bdt(best.total_price_paisa),
                }
            )
            record = self.transition(
                record,
                BookingState.SEATS_EVALUATED,
                note=f"Recommended {', '.join(best.seat_labels)} ({format_bdt(best.total_price_paisa)})",
            )

            # Revalidate live seat availability & price immediately before checkout preparation
            fresh_map = await self.provider.fetch_seat_map(show.id, pricing_hint=pricing_hint)
            ok, live_paisa, verify_msg = revalidate_selection(
                fresh_map,
                [s.seat_id for s in best.seats],
                max_total_budget_paisa=prefs.max_total_budget_paisa,
            )
            if not ok:
                return self.transition(
                    record,
                    BookingState.FAILED_RECOVERABLE,
                    note="Pre-checkout revalidation failed",
                    failure_reason=verify_msg,
                )

            # Check global daily spending limit before preparing checkout
            today_prefix = datetime.now(self.settings.tz).strftime("%Y-%m-%d")
            spent_today = self.db.daily_confirmed_spend_paisa(today_prefix)
            daily_cap_paisa = bdt_to_paisa(self.settings.daily_spend_limit_bdt)
            if effective_mode != BookingMode.INSTANT_ALERT and not record.is_simulated:
                if spent_today + live_paisa > daily_cap_paisa:
                    return self.transition(
                        record,
                        BookingState.FAILED_TERMINAL,
                        note="Daily spending limit enforced",
                        failure_reason=(
                            f"Booking ({format_bdt(live_paisa)}) would exceed daily spending cap "
                            f"({format_bdt(daily_cap_paisa)}, already spent {format_bdt(spent_today)})"
                        ),
                    )

            record = record.model_copy(
                update={"total_price_paisa": live_paisa, "total_price_display": format_bdt(live_paisa)}
            )
            record = self.transition(record, BookingState.BOOKING_PREPARED, note=verify_msg)

            # Mode A: Instant Alert stops cleanly at BOOKING_PREPARED (no purchase/reservation)
            if effective_mode == BookingMode.INSTANT_ALERT:
                self.db.log_audit("orchestrator", "instant_alert_prepared", record.id, {"seats": record.seat_labels})
                return record

            # Mode B: Assisted Booking transitions to AWAITING_AUTHORIZATION for user checkout/payment
            if effective_mode == BookingMode.ASSISTED_BOOKING:
                record = self.transition(
                    record,
                    BookingState.AWAITING_AUTHORIZATION,
                    note="Official checkout prepared; user authorization & payment required",
                )
                self.db.log_audit("orchestrator", "assisted_booking_ready", record.id, {"url": record.checkout_url})
                return record

            # Mode C: Authorized Automatic Purchase — enforce explicit opt-in & provider capability gates
            if not watchlist.auto_purchase_opt_in:
                return self.transition(
                    record,
                    BookingState.AWAITING_AUTHORIZATION,
                    note="Auto-purchase opt-in not enabled on watchlist; awaiting manual authorization",
                )
            if not self.settings.allow_live_purchases:
                return self.transition(
                    record,
                    BookingState.AWAITING_AUTHORIZATION,
                    note="Global CINESNIPER_ALLOW_LIVE_PURCHASES=false; awaiting manual authorization",
                )
            if not caps.supports_unattended_auto_purchase:
                return self.transition(
                    record,
                    BookingState.AWAITING_AUTHORIZATION,
                    note=caps.unattended_blocker_reason
                    or "Provider requires interactive authentication/payment; transitioning to AWAITING_AUTHORIZATION",
                )

            # Should a future provider genuinely support authorized unattended payment:
            return self.transition(
                record,
                BookingState.AWAITING_AUTHORIZATION,
                note="Interactive authorization required",
            )

    def cancel_booking(self, booking_id: str, actor: str = "user") -> BookingRecord | None:
        rec = self.db.get_booking(booking_id)
        if not rec:
            return None
        if rec.state in {BookingState.BOOKING_CONFIRMED, BookingState.CANCELLED, BookingState.EXPIRED, BookingState.FAILED_TERMINAL}:
            return rec
        updated = self.transition(rec, BookingState.CANCELLED, note=f"Cancelled by {actor}")
        self.db.log_audit(actor, "booking_cancelled", booking_id, {})
        return updated

    def confirm_external_booking(self, booking_id: str, provider_reference: str, actor: str = "user") -> BookingRecord:
        """Record genuine provider booking confirmation after user completes hosted checkout."""
        rec = self.db.get_booking(booking_id)
        if not rec:
            raise KeyError(f"Booking {booking_id} not found")
        if rec.is_simulated:
            raise ValueError("Cannot mark a simulated dry-run booking as a live confirmed purchase")
        if not provider_reference.strip():
            raise ValueError("A genuine provider booking reference is required for confirmation")
        updated = self.transition(
            rec,
            BookingState.BOOKING_CONFIRMED,
            note=f"Confirmed with provider reference {provider_reference.strip()}",
            provider_reference=provider_reference.strip(),
        )
        self.db.log_audit(actor, "booking_confirmed", booking_id, {"ref": provider_reference.strip()})
        return updated

    def reconcile_uncertain_booking(self, booking_id: str, provider_confirmed: bool | None, reference: str | None = None) -> BookingRecord:
        """Safely reconcile ambiguous payment states without ever blindly retrying a charge."""
        rec = self.db.get_booking(booking_id)
        if not rec:
            raise KeyError(f"Booking {booking_id} not found")
        if rec.state not in {BookingState.PAYMENT_PENDING, BookingState.CONFIRMATION_PENDING}:
            return rec
        if provider_confirmed is True and reference:
            return self.transition(
                rec,
                BookingState.BOOKING_CONFIRMED,
                note="Reconciled as confirmed by provider",
                provider_reference=reference,
            )
        if provider_confirmed is False:
            return self.transition(
                rec,
                BookingState.FAILED_TERMINAL,
                note="Reconciled as failed/unpaid by provider",
                failure_reason="Provider confirmed transaction did not complete",
            )
        # Still uncertain: move to CONFIRMATION_PENDING and block retries
        if rec.state == BookingState.PAYMENT_PENDING:
            return self.transition(
                rec,
                BookingState.CONFIRMATION_PENDING,
                note="Transaction status still ambiguous; awaiting explicit reconciliation",
            )
        return rec
