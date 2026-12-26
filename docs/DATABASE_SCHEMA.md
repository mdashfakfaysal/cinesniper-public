# SQLite Database Schema (`data/cinesniper.db`)

CineSniper uses SQLite in **WAL mode** (`journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=15000`, `foreign_keys=ON`) with versioned migrations tracked in `schema_migrations` (current version: `1`). All SQL statements are strictly parameterized — zero dynamic value interpolation.

## Tables

### 1. `schema_migrations`
Tracks applied schema versions (`version INTEGER PRIMARY KEY`, `applied_at TEXT`).

### 2. `watchlists`
Persistent user-configured movie watch targets:
- Identity & title matching: `id (PK)`, `movie_title`, `alternative_titles_json`, `matched_movie_id`, `matched_movie_title`, `match_confidence`
- Screening filters: `preferred_branches_json`, `allow_alternative_branches`, `preferred_dates_json`, `opening_day_only`, `first_available_screening`, `preferred_showtimes_json`, `alternative_showtimes_json`, `preferred_formats_json`
- Seating & budget: `ticket_count`, `max_total_budget_bdt`, `preferred_seat_category`, `preferred_rows_json`, `prohibited_rows_json`, `preferred_seats_json`, `require_adjacent`, `allow_alternative_seats`
- Controls: `notify_telegram`, `notify_desktop`, `booking_mode`, `status`, `expires_at`, `auto_purchase_opt_in`, `created_at`, `updated_at`

### 3. `bookings`
Durable finite-state-machine records for every booking attempt:
- `id (PK)`, `idempotency_key (UNIQUE)` — enforces exact-once execution per `(watchlist_id, show_id, mode)`
- `watchlist_id`, `provider_id`, `mode`, `state`
- Screening snapshot: `movie_id`, `movie_title`, `venue_id`, `venue_name`, `show_id`, `show_date`, `show_time`, `show_format`
- Pricing & seats: `seat_labels_json`, `seat_category`, `ticket_count`, `total_price_paisa` (exact integer paisa), `currency ('BDT')`
- Handoff & audit: `checkout_url`, `provider_reference`, `failure_reason`, `is_simulated`, `state_history_json`, `created_at`, `updated_at`
- Indexes: `idx_bookings_watchlist`, `idx_bookings_state`, `idx_bookings_created`

### 4. `seen_shows`
Tracks every showtime observed by the monitoring engine (`show_id PK`, `movie_id`, `venue_id`, `show_date`, `show_time`, `first_seen_at`, `last_seen_at`, `last_available_seats`) for change detection across restarts.

### 5. `notifications_sent`
Notification deduplication ledger (`dedup_key PK`, `channel`, `watchlist_id`, `booking_id`, `summary`, `sent_at`). Prevents duplicate Telegram/desktop alerts on identical events.

### 6. `monitor_kv`
Durable key-value store for engine state (`last_shows_hash`, `emergency_stop`).

### 7. `analytics_events`
Time-series telemetry (`id`, `event_type`, `latency_ms`, `payload_json`, `created_at`) indexed by `(event_type, created_at)`.

### 8. `audit_logs`
Immutable operational & security audit trail (`id`, `actor`, `action`, `target_id`, `details_json`, `created_at`).

### 9. `action_tokens`
Short-lived single-use cryptographic action tokens for Telegram callbacks (`token_hash PK`, `action`, `target_id`, `user_id`, `expires_at`, `used_at`). Raw tokens are never stored — only SHA-256 hashes.
