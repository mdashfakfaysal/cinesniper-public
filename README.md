# CineSniper

[Explore the interactive demo](https://mdashfakfaysal.github.io/cinesniper-public/) · [Seat planner](https://mdashfakfaysal.github.io/cinesniper-public/seats/) · [Architecture](docs/ARCHITECTURE.md)

CineSniper watches for new screenings at STAR Cineplex Bangladesh. Pick a film, set a budget, and compare groups of seats by distance from the screen, price and proximity to each other. The local monitor keeps checking while the dashboard is closed. You authorize payment at the cinema's checkout.

**Try it in your browser.** Add a film in Movie Explorer, then open Seat Intelligence and adjust the ticket count or budget. The public demo uses sample screenings, simplified browser-side ranking and temporary watchlists. Refresh to reset. It cannot send alerts, reserve seats or take payments.

![CineSniper seat planner showing ranked seating options](docs/preview.png)

Built with React, TypeScript, FastAPI and SQLite. This independent project is unaffiliated with STAR Cineplex.
## Key Capabilities

- **Verified Live STAR Cineplex Integration:** Connects directly to STAR Cineplex's December 2026 public JSON API (`api.kichole.com`) across all **9 active branches** (`BSC`, `SS`, `SKS`, `SNY`, `BMM`, `BLI`, `CPU`, `NRG`, `FLS`) using a single shared async HTTPX fetch (`GET /inventory/api/shows`) rather than browser-per-watchlist polling.
- **Intelligent Movie Watchlist:** Fuzzy + alias + subtitle + roman-numeral title matching with strict certainty gating (uncertain matches never auto-purchase).
- **Geometry-Aware Seat Intelligence:** Understands real screen-to-back row ordering (`reverseRowOrder`), authoritative aisles (`aisleAfterColumns`), missing seats, irregular row lengths, wheelchair seats, couple seats, multi-tier BDT pricing (exact integer paisa math), and configurable weights.
- **Persistent Booking State Machine:** SQLite WAL persistence, deterministic idempotency keys, concurrent lock guards, daily BDT spend limits, one-booking-per-watchlist default, emergency stop, and uncertain payment reconciliation.
- **Three Operating Modes:**
  - **Mode A (`instant_alert`):** Detect, recommend optimal seats, alert with official link.
  - **Mode B (`assisted_booking`, default):** Revalidate live seats & BDT budget, create durable booking record (`AWAITING_AUTHORIZATION`), open official checkout for user payment auth.
  - **Mode C (`auto_purchase`):** Strictly opt-in & provider-gated; transitions cleanly to `AWAITING_AUTHORIZATION` because STAR Cineplex enforces Cloudflare Turnstile login and interactive SSLCommerz/BanglaQR payment authorization.
- **Optional Telegram Control Center:** All 14 commands (`/start`, `/status`, `/movies`, `/watch`, `/watchlist`, `/seats`, `/bookings`, `/pause`, `/resume`, `/cancel`, `/settings`, `/health`, `/help`, `/stopall`) restricted to explicitly allowlisted numeric user IDs with single-use cryptographic callback tokens.
- **Dry-Run Simulation Mode:** Deterministic local fixtures (`fixtures/star_cineplex_sample.json`) clearly labeled `[SIMULATED]` for zero-risk testing.

---

## Quick Start (Windows Local-First)

With Python 3.12 and Node 22 installed, build the dashboard and install backend dependencies from the repository root.

```powershell
py -3.12 -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

### 1. Configure Environment (Optional)
```powershell
Copy-Item .env.example .env
# Edit .env only if enabling Telegram or customizing polling/budget defaults.
# Live public STAR Cineplex monitoring works out of the box with zero credentials.
```

### 2. Launch Backend + Dashboard
```powershell
.\scripts\start_cinesniper.ps1
```
Open **`http://127.0.0.1:8420`** in your browser.

### 3. Run Headless Background Daemon (Independent of Dashboard)
Closing the browser dashboard does **not** stop the standalone daemon:
```powershell
.\backend\.venv\Scripts\python.exe scripts\run_daemon.py
```
To auto-start on Windows logon:
```powershell
.\scripts\install_windows_task.ps1
```
> **Important:** A local PC cannot continue monitoring while powered off or sleeping. For 24/7 operation, deploy the included `docker-compose.yml` on an always-on host where permitted by Cloudflare/provider policy.

---

## Deploy

### Windows PC

Use the dashboard and monitor in one process. Register the dashboard to start at Windows logon, or launch it manually using Quick Start. Stop any existing manually launched server or headless daemon before starting the scheduled task.

```powershell
.\scripts\install_windows_task.ps1 -Dashboard
Start-ScheduledTask -TaskName CineSniperMonitorDaemon
```

Open [CineSniper](http://127.0.0.1:8420). For a ticket drop, create an **Assisted booking** watchlist with the movie title and your ticket count, venues, and budget. Keep Windows awake with desktop notifications enabled. When CineSniper detects a match, use **Open Official Checkout** to select available seats and complete payment at STAR Cineplex. Keep `CINESNIPER_ALLOW_LIVE_PURCHASES=false`.

### Persistent container

Deploy exactly one replica and disable autoscaling. Give the non-root container user write access to the persistent volume at `/app/data` and the log directory at `/app/logs`. Docker Compose publishes port 8420 on loopback. For remote use, put HTTPS in front of the backend and configure a strong `CINESNIPER_API_TOKEN` through the host's secret store. The dashboard accepts it on the unlock screen. Keep Telegram disabled unless you configure its token and allowed user IDs.

Use the SQLite backup script from a local scheduler or container host. It snapshots the database with the WAL in use and retains the newest seven snapshots by default. Keep the destination private. For a restore, stop CineSniper, save the current database and its WAL/SHM files together, move them out of the active path, restore the snapshot to the configured database path, then restart.

```powershell
.\backend\.venv\Scripts\python.exe scripts/backup_sqlite.py --database data/cinesniper.db --directory data/backups
```

In a container, the equivalent command is `python /app/scripts/backup_sqlite.py --database /app/data/cinesniper.db --directory /app/data/backups`. Run a single scheduled backup job.

### Public demo

Run `cd frontend`, then `npm ci` and `npm run build:demo`. The GitHub Pages workflow and Vercel configuration publish only the static demo. Keep the persistent backend and all credentials private.

## Documentation Index

| Document | Purpose |
| --- | --- |
| [`docs/CINEPLEX_RESEARCH.md`](docs/CINEPLEX_RESEARCH.md) | Live Dec 2026 STAR Cineplex API, geometry, auth & payment findings |
| [`docs/REFERENCE_REPOSITORY_AUDIT.md`](docs/REFERENCE_REPOSITORY_AUDIT.md) | Security & architecture audit of reference GitHub repositories |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System design, module boundaries, and stack rationale |
| [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) | FastAPI REST contract for dashboard & automation clients |
| [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) | SQLite WAL schema and migration versioning |
| [`docs/BOOKING_STATE_MACHINE.md`](docs/BOOKING_STATE_MACHINE.md) | State graph, idempotency, spending caps, and reconciliation |
| [`docs/SEAT_SELECTION_ALGORITHM.md`](docs/SEAT_SELECTION_ALGORITHM.md) | Geometry model, scoring weights, and hard constraints |
| [`docs/SECURITY_AUDIT.md`](docs/SECURITY_AUDIT.md) | Dependency, code, secret, and threat audit |
| [`docs/PERFORMANCE_REPORT.md`](docs/PERFORMANCE_REPORT.md) | Real measured latencies, memory, CPU, and bundle size |
| [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md) | Automated test coverage and pass results |
| [`docs/KNOWN_LIMITATIONS.md`](docs/KNOWN_LIMITATIONS.md) | Provider restrictions and operational trade-offs |




