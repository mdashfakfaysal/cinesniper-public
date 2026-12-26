# CineSniper System Architecture

## 1. High-Level Overview

CineSniper is a single-process, ultra-lean asynchronous application with cleanly separated domain modules:

```text
                    +-------------------------------------------+
                    |   STAR Cineplex Public API (api.kichole)  |
                    |   GET /venues, /movies, /shows, /seats    |
                    +---------------------+---------------------+
                                          | Async HTTPX (Keep-Alive, ~58ms)
                                          v
+--------------------+     +-----------------------------+     +------------------------+
| React + TS + Vite  |<--->|   FastAPI REST + Static UI  |     |  Telegram Control Bot  |
| Dashboard (7 views)|     |   (127.0.0.1:8420)          |     |  (Async HTTPX Polling) |
+--------------------+     +--------------+--------------+     +-----------+------------+
                                          |                                |
                           +--------------+--------------------------------+
                           v
              +----------------------------+      +-------------------------------+
              |  MonitoringEngine (Async)  |----->| Movie & Showtime Matcher      |
              |  - Shared catalogue cache  |      | (Confidence-gated matching)   |
              |  - SHA-256 diffing         |      +---------------+---------------+
              |  - Adaptive intervals      |                      v
              |  - CircuitBreaker          |      +-------------------------------+
              +-------------+--------------+      | Seat Intelligence Engine      |
                            |                     | (Geometry, aisles, BDT budget)|
                            v                     +---------------+---------------+
              +----------------------------+                      |
              |  SQLite WAL Persistence    |<---------------------+
              |  (Single-Instance OS Lock) |      +-------------------------------+
              |  - watchlists, bookings    |<---->| BookingOrchestrator (FSM)     |
              |  - seen_shows, audit_logs  |      | Idempotency + Spend Limits    |
              +----------------------------+      +-------------------------------+
```

## 2. Major Architectural Decisions

1. **Direct Async HTTPX over Browser-Heavy Monitoring:**
   - Phase 0 confirmed STAR Cineplex migrated to `starcineplex.com` + public `api.kichole.com` JSON endpoints.
   - Fetching `GET /inventory/api/shows` retrieves **all 241 showtimes across all 9 branches in ~58 ms** without launching Chromium, avoiding ~300–500 MB RAM per browser process and eliminating unnecessary asset/image downloads.
2. **Zero Extra Heavy Frameworks (No Redis, Celery, Playwright-daemon, or Paid AI APIs):**
   - Python `asyncio` + SQLite WAL + OS file lock deliver durable background monitoring in **~55 MB RSS** and **0% idle CPU**.
   - Telegram bot uses the existing `httpx.AsyncClient` directly (~240 lines), eliminating third-party bot framework bloat.
3. **Provider Adapter Decoupling (`backend/providers/base.py`):**
   - All domain engines interact strictly with `CinemaProvider`.
   - `StarCineplexProvider` implements live STAR Cineplex integration; `DryRunProvider` implements deterministic fixture replay (`SIMULATED`). Future providers (e.g. Blockbuster Cinemas) drop in cleanly without touching matching, seat intelligence, booking FSM, or UI.
4. **Independent Daemon vs. Dashboard:**
   - `scripts/run_daemon.py` runs the monitoring & Telegram services headlessly with no web UI required; closing the dashboard tab never interrupts background monitoring.
   - `SingleInstanceLock` (`backend/app/instance_lock.py`) prevents accidental duplicate daemons competing over the same SQLite database.
