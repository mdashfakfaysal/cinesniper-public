# Booking Orchestration State Machine

Implemented in [`backend/booking/orchestrator.py`](../backend/booking/orchestrator.py) and persisted durably to SQLite (`bookings.state` + `bookings.state_history_json`).

## State Graph

```text
WATCHING -> MOVIE_DISCOVERED -> SHOWTIME_AVAILABLE -> SHOWTIME_MATCHED
    -> SEATS_EVALUATED -> BOOKING_PREPARED
        ├─ (Mode A: instant_alert) ─────────────► [Stops cleanly; notifies user]
        ├─ (Mode B: assisted_booking) ──────────► AWAITING_AUTHORIZATION
        └─ (Mode C: auto_purchase, gated) ──────► AWAITING_AUTHORIZATION (STAR Cineplex Turnstile/SSLCommerz)
                                                        │
                     ┌──────────────────────────────────┼───────────────────────────────┐
                     ▼                                  ▼                               ▼
               PAYMENT_PENDING ──────────────► CONFIRMATION_PENDING             BOOKING_CONFIRMED (terminal)
                     │                                  │
                     └──────────────► FAILED_TERMINAL / EXPIRED / CANCELLED (terminal)
```

## Safety & Financial Invariants

1. **Validated Transitions Only:** Every state change passes through `ALLOWED_TRANSITIONS`; any illegal transition raises `InvalidStateTransitionError`. Terminal states (`BOOKING_CONFIRMED`, `FAILED_TERMINAL`, `CANCELLED`, `EXPIRED`) cannot transition further.
2. **Idempotency & Concurrency Lock:** Each booking attempt acquires an `asyncio.Lock` keyed by `wl:{watchlist_id}` and computes `idempotency_key = sha256(f"{watchlist_id}:{show_id}:{mode}")[:32]`, backed by a `UNIQUE` SQLite constraint. Concurrent identical events return the existing durable record.
3. **One Booking Per Watchlist (Default):** Checked atomically inside the per-watchlist lock before creating a new non-alert workflow, preventing duplicate ticket purchases across multiple showtimes for the same watchlist.
4. **Pre-Checkout Revalidation:** Immediately before transitioning `SEATS_EVALUATED -> BOOKING_PREPARED`, CineSniper re-fetches live availability (`fetch_seat_map`) and executes `revalidate_selection()` to catch disappeared seats or BDT price increases exceeding the configured budget.
5. **Daily Spending Limit:** Enforced in integer paisa (`CINESNIPER_DAILY_SPEND_LIMIT_BDT`) against `bookings` created on the current `Asia/Dhaka` calendar date.
6. **Uncertain Match Guardrail:** If movie title match confidence is `< 0.88`, `AUTO_PURCHASE` is automatically downgraded to `INSTANT_ALERT`.
7. **Uncertain Payment Reconciliation:** `reconcile_uncertain_booking()` moves ambiguous `PAYMENT_PENDING` records to `CONFIRMATION_PENDING` and blocks retries until explicit confirmation or failure is recorded.
8. **Simulated Isolation:** `confirm_external_booking()` rejects simulated bookings (`is_simulated=True`) so a dry-run can never be reported as a live confirmed ticket.
