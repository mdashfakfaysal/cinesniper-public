# CineSniper REST API Reference

**Base URL:** `http://127.0.0.1:8420`  
When `CINESNIPER_API_TOKEN` is configured, every `/api/*` route requires `Authorization: Bearer <CINESNIPER_API_TOKEN>` except `GET /api/health`. Protected routes return `401` for a missing Bearer token and `403` for an invalid token. Without a configured token, local clients can use the API without an authorization header.

## System & Monitoring

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Returns `{"status":"ok"}` without a valid token when authentication is configured. Authorized requests get runtime health, timezone (`Asia/Dhaka`), memory, CPU, monitor status, circuit breaker and catalogue counts. |
| `POST` | `/api/monitor/start` | Start background monitoring loop |
| `POST` | `/api/monitor/stop` | Stop background monitoring loop |
| `POST` | `/api/monitor/poll?force_evaluate=true` | Execute an immediate monitoring poll cycle and return provider + internal latency |
| `POST` | `/api/emergency-stop` | Immediately halt monitoring and block all booking orchestration |
| `POST` | `/api/emergency-stop/clear` | Clear emergency stop state |

## Cinema Catalogue & Showtimes

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/venues` | List all active branches (9 STAR Cineplex branches live) |
| `GET` | `/api/movies?status=now_showing\|upcoming&q=` | Search now-showing and upcoming movies |
| `GET` | `/api/shows?movie_id=&venue_id=&date=` | List cached showtimes with availability counts & BDT paisa price ranges |

## Seat Intelligence

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/shows/{show_id}/seats?ticket_count=2&max_budget_bdt=2000&category=&require_adjacent=true` | Fetch live auditorium seat map + top 5 ranked seat recommendations + official checkout URL |
| `POST` | `/api/seats/evaluate` | Evaluate custom `SeatPreferences` (including custom `SeatWeights`, `preferred_rows`, `prohibited_rows`, `allow_wheelchair`) |

Both seat endpoints share a six-request burst allowance that replenishes by one request every two seconds. Manual polling allows one request every 15 seconds. These process-wide limits return `429` and a `Retry-After` header in seconds when exhausted.

## Watchlist Manager

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/watchlists?status=` | List watchlists (optionally filtered by `active`, `paused`, `completed`, `expired`) |
| `POST` | `/api/watchlists` | Create a new watchlist (`WatchlistCreate`) |
| `PATCH` | `/api/watchlists/{id}` | Partially update watchlist constraints or pause/resume (`WatchlistUpdate`) |
| `DELETE` | `/api/watchlists/{id}` | Delete a watchlist |

## Booking Center

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/bookings?limit=100` | List durable booking workflow records with full `state_history` |
| `POST` | `/api/bookings/{id}/cancel` | Transition non-terminal booking to `CANCELLED` |
| `POST` | `/api/bookings/{id}/confirm` | Record genuine provider confirmation reference (`{"provider_reference": "..."}`); rejected for simulated bookings |
| `POST` | `/api/bookings/{id}/reconcile` | Safely reconcile uncertain `PAYMENT_PENDING` / `CONFIRMATION_PENDING` bookings |

## Analytics, Settings & Dry-Run

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/analytics` | Aggregated latency stats, booking outcomes, recent notifications, audit logs, process resources |
| `GET` | `/api/settings` | Non-secret settings snapshot and active provider capabilities |
| `PATCH` | `/api/settings` | Update polling bounds, daily BDT cap, provider mode (`live`/`dry_run`), or Telegram config (bot token persisted to OS keyring) |
| `POST` | `/api/dry-run/inject-release` | *(Dry-run mode only)* Inject a simulated ticket drop and trigger an immediate detection cycle |
