"""SQLite WAL persistence layer with versioned migrations and parameterized queries."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.currency import format_bdt
from app.models import (
    BookingMode,
    BookingRecord,
    BookingState,
    WatchlistCreate,
    WatchlistRecord,
    WatchlistStatus,
    WatchlistUpdate,
)

SCHEMA_VERSION = 1

MIGRATION_V1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watchlists (
    id TEXT PRIMARY KEY,
    movie_title TEXT NOT NULL,
    alternative_titles_json TEXT NOT NULL DEFAULT '[]',
    preferred_branches_json TEXT NOT NULL DEFAULT '[]',
    allow_alternative_branches INTEGER NOT NULL DEFAULT 0,
    preferred_dates_json TEXT NOT NULL DEFAULT '[]',
    opening_day_only INTEGER NOT NULL DEFAULT 0,
    first_available_screening INTEGER NOT NULL DEFAULT 0,
    preferred_showtimes_json TEXT NOT NULL DEFAULT '[]',
    alternative_showtimes_json TEXT NOT NULL DEFAULT '[]',
    preferred_formats_json TEXT NOT NULL DEFAULT '[]',
    ticket_count INTEGER NOT NULL DEFAULT 2,
    max_total_budget_bdt INTEGER NOT NULL DEFAULT 2000,
    preferred_seat_category TEXT,
    preferred_rows_json TEXT NOT NULL DEFAULT '[]',
    prohibited_rows_json TEXT NOT NULL DEFAULT '[]',
    preferred_seats_json TEXT NOT NULL DEFAULT '[]',
    require_adjacent INTEGER NOT NULL DEFAULT 1,
    allow_alternative_seats INTEGER NOT NULL DEFAULT 1,
    notify_telegram INTEGER NOT NULL DEFAULT 1,
    notify_desktop INTEGER NOT NULL DEFAULT 1,
    booking_mode TEXT NOT NULL DEFAULT 'assisted_booking',
    status TEXT NOT NULL DEFAULT 'active',
    expires_at TEXT,
    auto_purchase_opt_in INTEGER NOT NULL DEFAULT 0,
    matched_movie_id TEXT,
    matched_movie_title TEXT,
    match_confidence REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    id TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    watchlist_id TEXT,
    provider_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    state TEXT NOT NULL,
    movie_id TEXT NOT NULL,
    movie_title TEXT NOT NULL,
    venue_id TEXT NOT NULL,
    venue_name TEXT NOT NULL,
    show_id TEXT NOT NULL,
    show_date TEXT NOT NULL,
    show_time TEXT NOT NULL,
    show_format TEXT NOT NULL DEFAULT '2D',
    seat_labels_json TEXT NOT NULL DEFAULT '[]',
    seat_category TEXT NOT NULL DEFAULT '',
    ticket_count INTEGER NOT NULL DEFAULT 0,
    total_price_paisa INTEGER NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'BDT',
    checkout_url TEXT NOT NULL DEFAULT '',
    provider_reference TEXT,
    failure_reason TEXT,
    is_simulated INTEGER NOT NULL DEFAULT 0,
    state_history_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bookings_watchlist ON bookings(watchlist_id);
CREATE INDEX IF NOT EXISTS idx_bookings_state ON bookings(state);
CREATE INDEX IF NOT EXISTS idx_bookings_created ON bookings(created_at);

CREATE TABLE IF NOT EXISTS seen_shows (
    show_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL,
    venue_id TEXT NOT NULL,
    show_date TEXT NOT NULL,
    show_time TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_available_seats INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS notifications_sent (
    dedup_key TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    watchlist_id TEXT,
    booking_id TEXT,
    summary TEXT NOT NULL,
    sent_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS monitor_kv (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    latency_ms REAL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_analytics_type_ts ON analytics_events(event_type, created_at);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target_id TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS action_tokens (
    token_hash TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    target_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Thread-safe SQLite WAL database with busy timeout and versioned schema."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self.db_path),
            timeout=15.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._configure()
        self._migrate()

    def _configure(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.execute("PRAGMA busy_timeout=15000;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._conn.commit()

    def _migrate(self) -> None:
        with self._lock:
            self._conn.executescript(MIGRATION_V1)
            row = self._conn.execute(
                "SELECT version FROM schema_migrations WHERE version = ?",
                (SCHEMA_VERSION,),
            ).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, _utc_now()),
                )
            self._conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ Watchlists
    def _row_to_watchlist(self, row: sqlite3.Row) -> WatchlistRecord:
        return WatchlistRecord(
            id=row["id"],
            movie_title=row["movie_title"],
            alternative_titles=json.loads(row["alternative_titles_json"]),
            preferred_branches=json.loads(row["preferred_branches_json"]),
            allow_alternative_branches=bool(row["allow_alternative_branches"]),
            preferred_dates=json.loads(row["preferred_dates_json"]),
            opening_day_only=bool(row["opening_day_only"]),
            first_available_screening=bool(row["first_available_screening"]),
            preferred_showtimes=json.loads(row["preferred_showtimes_json"]),
            alternative_showtimes=json.loads(row["alternative_showtimes_json"]),
            preferred_formats=json.loads(row["preferred_formats_json"]),
            ticket_count=row["ticket_count"],
            max_total_budget_bdt=row["max_total_budget_bdt"],
            preferred_seat_category=row["preferred_seat_category"],
            preferred_rows=json.loads(row["preferred_rows_json"]),
            prohibited_rows=json.loads(row["prohibited_rows_json"]),
            preferred_seats=json.loads(row["preferred_seats_json"]),
            require_adjacent=bool(row["require_adjacent"]),
            allow_alternative_seats=bool(row["allow_alternative_seats"]),
            notify_telegram=bool(row["notify_telegram"]),
            notify_desktop=bool(row["notify_desktop"]),
            booking_mode=BookingMode(row["booking_mode"]),
            status=WatchlistStatus(row["status"]),
            expires_at=row["expires_at"],
            auto_purchase_opt_in=bool(row["auto_purchase_opt_in"]),
            matched_movie_id=row["matched_movie_id"],
            matched_movie_title=row["matched_movie_title"],
            match_confidence=row["match_confidence"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def create_watchlist(self, data: WatchlistCreate) -> WatchlistRecord:
        wid = str(uuid.uuid4())
        now = _utc_now()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO watchlists (
                    id, movie_title, alternative_titles_json, preferred_branches_json,
                    allow_alternative_branches, preferred_dates_json, opening_day_only,
                    first_available_screening, preferred_showtimes_json, alternative_showtimes_json,
                    preferred_formats_json, ticket_count, max_total_budget_bdt,
                    preferred_seat_category, preferred_rows_json, prohibited_rows_json,
                    preferred_seats_json, require_adjacent, allow_alternative_seats,
                    notify_telegram, notify_desktop, booking_mode, status, expires_at,
                    auto_purchase_opt_in, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    wid,
                    data.movie_title.strip(),
                    json.dumps(data.alternative_titles),
                    json.dumps(data.preferred_branches),
                    int(data.allow_alternative_branches),
                    json.dumps(data.preferred_dates),
                    int(data.opening_day_only),
                    int(data.first_available_screening),
                    json.dumps(data.preferred_showtimes),
                    json.dumps(data.alternative_showtimes),
                    json.dumps(data.preferred_formats),
                    data.ticket_count,
                    data.max_total_budget_bdt,
                    data.preferred_seat_category,
                    json.dumps(data.preferred_rows),
                    json.dumps(data.prohibited_rows),
                    json.dumps(data.preferred_seats),
                    int(data.require_adjacent),
                    int(data.allow_alternative_seats),
                    int(data.notify_telegram),
                    int(data.notify_desktop),
                    data.booking_mode.value,
                    WatchlistStatus.ACTIVE.value,
                    data.expires_at,
                    int(data.auto_purchase_opt_in),
                    now,
                    now,
                ),
            )
        rec = self.get_watchlist(wid)
        assert rec is not None
        return rec

    def get_watchlist(self, watchlist_id: str) -> WatchlistRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM watchlists WHERE id = ?", (watchlist_id,)).fetchone()
            return self._row_to_watchlist(row) if row else None

    def list_watchlists(self, status: WatchlistStatus | None = None) -> list[WatchlistRecord]:
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM watchlists WHERE status = ? ORDER BY created_at DESC",
                    (status.value,),
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM watchlists ORDER BY created_at DESC").fetchall()
            return [self._row_to_watchlist(r) for r in rows]

    def update_watchlist(self, watchlist_id: str, patch: WatchlistUpdate) -> WatchlistRecord | None:
        existing = self.get_watchlist(watchlist_id)
        if not existing:
            return None
        updates: dict[str, Any] = {}
        data = patch.model_dump(exclude_unset=True)
        json_cols = {
            "alternative_titles": "alternative_titles_json",
            "preferred_branches": "preferred_branches_json",
            "preferred_dates": "preferred_dates_json",
            "preferred_showtimes": "preferred_showtimes_json",
            "alternative_showtimes": "alternative_showtimes_json",
            "preferred_formats": "preferred_formats_json",
            "preferred_rows": "preferred_rows_json",
            "prohibited_rows": "prohibited_rows_json",
            "preferred_seats": "preferred_seats_json",
        }
        bool_cols = {
            "allow_alternative_branches",
            "opening_day_only",
            "first_available_screening",
            "require_adjacent",
            "allow_alternative_seats",
            "notify_telegram",
            "notify_desktop",
            "auto_purchase_opt_in",
        }
        for k, v in data.items():
            if k in json_cols:
                updates[json_cols[k]] = json.dumps(v)
            elif k in bool_cols:
                updates[k] = int(bool(v))
            elif isinstance(v, (BookingMode, WatchlistStatus)):
                updates[k] = v.value
            else:
                updates[k] = v
        if not updates:
            return existing
        updates["updated_at"] = _utc_now()
        set_clause = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [watchlist_id]
        with self.transaction() as conn:
            conn.execute(f"UPDATE watchlists SET {set_clause} WHERE id = ?", params)
        return self.get_watchlist(watchlist_id)

    def set_watchlist_match(self, watchlist_id: str, movie_id: str, movie_title: str, confidence: float) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE watchlists
                SET matched_movie_id = ?, matched_movie_title = ?, match_confidence = ?, updated_at = ?
                WHERE id = ?
                """,
                (movie_id, movie_title, confidence, _utc_now(), watchlist_id),
            )

    def delete_watchlist(self, watchlist_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM watchlists WHERE id = ?", (watchlist_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------ Bookings
    def _row_to_booking(self, row: sqlite3.Row) -> BookingRecord:
        paisa = row["total_price_paisa"]
        return BookingRecord(
            id=row["id"],
            idempotency_key=row["idempotency_key"],
            watchlist_id=row["watchlist_id"],
            provider_id=row["provider_id"],
            mode=BookingMode(row["mode"]),
            state=BookingState(row["state"]),
            movie_id=row["movie_id"],
            movie_title=row["movie_title"],
            venue_id=row["venue_id"],
            venue_name=row["venue_name"],
            show_id=row["show_id"],
            show_date=row["show_date"],
            show_time=row["show_time"],
            show_format=row["show_format"],
            seat_labels=json.loads(row["seat_labels_json"]),
            seat_category=row["seat_category"],
            ticket_count=row["ticket_count"],
            total_price_paisa=paisa,
            total_price_display=format_bdt(paisa),
            currency=row["currency"],
            checkout_url=row["checkout_url"],
            provider_reference=row["provider_reference"],
            failure_reason=row["failure_reason"],
            is_simulated=bool(row["is_simulated"]),
            state_history=json.loads(row["state_history_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_booking_by_idempotency(self, idempotency_key: str) -> BookingRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM bookings WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            return self._row_to_booking(row) if row else None

    def get_booking(self, booking_id: str) -> BookingRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            return self._row_to_booking(row) if row else None

    def list_bookings(self, limit: int = 100) -> list[BookingRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM bookings ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._row_to_booking(r) for r in rows]

    def has_completed_booking_for_watchlist(self, watchlist_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT 1 FROM bookings
                WHERE watchlist_id = ? AND state IN (?, ?, ?, ?)
                LIMIT 1
                """,
                (
                    watchlist_id,
                    BookingState.BOOKING_CONFIRMED.value,
                    BookingState.PAYMENT_PENDING.value,
                    BookingState.CONFIRMATION_PENDING.value,
                    BookingState.AWAITING_AUTHORIZATION.value,
                ),
            ).fetchone()
            return row is not None

    def daily_confirmed_spend_paisa(self, date_prefix_utc_or_local: str) -> int:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COALESCE(SUM(total_price_paisa), 0) AS total
                FROM bookings
                WHERE state IN (?, ?, ?) AND created_at LIKE ? AND is_simulated = 0
                """,
                (
                    BookingState.BOOKING_CONFIRMED.value,
                    BookingState.PAYMENT_PENDING.value,
                    BookingState.CONFIRMATION_PENDING.value,
                    f"{date_prefix_utc_or_local}%",
                ),
            ).fetchone()
            return int(row["total"]) if row else 0

    def upsert_booking(self, record: BookingRecord) -> BookingRecord:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO bookings (
                    id, idempotency_key, watchlist_id, provider_id, mode, state,
                    movie_id, movie_title, venue_id, venue_name, show_id,
                    show_date, show_time, show_format, seat_labels_json, seat_category,
                    ticket_count, total_price_paisa, currency, checkout_url,
                    provider_reference, failure_reason, is_simulated, state_history_json,
                    created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    state = excluded.state,
                    seat_labels_json = excluded.seat_labels_json,
                    seat_category = excluded.seat_category,
                    ticket_count = excluded.ticket_count,
                    total_price_paisa = excluded.total_price_paisa,
                    checkout_url = excluded.checkout_url,
                    provider_reference = excluded.provider_reference,
                    failure_reason = excluded.failure_reason,
                    state_history_json = excluded.state_history_json,
                    updated_at = excluded.updated_at
                """,
                (
                    record.id,
                    record.idempotency_key,
                    record.watchlist_id,
                    record.provider_id,
                    record.mode.value,
                    record.state.value,
                    record.movie_id,
                    record.movie_title,
                    record.venue_id,
                    record.venue_name,
                    record.show_id,
                    record.show_date,
                    record.show_time,
                    record.show_format,
                    json.dumps(record.seat_labels),
                    record.seat_category,
                    record.ticket_count,
                    record.total_price_paisa,
                    record.currency,
                    record.checkout_url,
                    record.provider_reference,
                    record.failure_reason,
                    int(record.is_simulated),
                    json.dumps(record.state_history),
                    record.created_at,
                    record.updated_at,
                ),
            )
        return record

    # ------------------------------------------------------------------ Seen Shows & Dedup
    def get_seen_show_ids(self) -> set[str]:
        with self._lock:
            rows = self._conn.execute("SELECT show_id FROM seen_shows").fetchall()
            return {r["show_id"] for r in rows}

    def record_seen_shows(self, shows: list[tuple[str, str, str, str, str, int]]) -> list[str]:
        """Upsert seen shows and return list of newly discovered show IDs."""
        now = _utc_now()
        existing = self.get_seen_show_ids()
        new_ids: list[str] = []
        with self.transaction() as conn:
            for show_id, movie_id, venue_id, show_date, show_time, avail in shows:
                if show_id not in existing:
                    new_ids.append(show_id)
                conn.execute(
                    """
                    INSERT INTO seen_shows (show_id, movie_id, venue_id, show_date, show_time, first_seen_at, last_seen_at, last_available_seats)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(show_id) DO UPDATE SET
                        last_seen_at = excluded.last_seen_at,
                        last_available_seats = excluded.last_available_seats
                    """,
                    (show_id, movie_id, venue_id, show_date, show_time, now, now, avail),
                )
        return new_ids

    def was_notified(self, dedup_key: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM notifications_sent WHERE dedup_key = ?", (dedup_key,)
            ).fetchone()
            return row is not None

    def record_notification(
        self, dedup_key: str, channel: str, summary: str, watchlist_id: str | None = None, booking_id: str | None = None
    ) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO notifications_sent (dedup_key, channel, watchlist_id, booking_id, summary, sent_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (dedup_key, channel, watchlist_id, booking_id, summary, _utc_now()),
            )
            return cur.rowcount > 0

    def list_notifications(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM notifications_sent ORDER BY sent_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------ KV / Analytics / Audit
    def kv_get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value_json FROM monitor_kv WHERE key = ?", (key,)).fetchone()
            return json.loads(row["value_json"]) if row else default

    def kv_set(self, key: str, value: Any) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO monitor_kv (key, value_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), _utc_now()),
            )

    def log_analytics(self, event_type: str, latency_ms: float | None = None, payload: dict[str, Any] | None = None) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO analytics_events (event_type, latency_ms, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (event_type, latency_ms, json.dumps(payload or {}), _utc_now()),
            )

    def get_analytics_summary(self, limit_events: int = 200) -> dict[str, Any]:
        with self._lock:
            counts = {
                r["event_type"]: r["cnt"]
                for r in self._conn.execute(
                    "SELECT event_type, COUNT(*) AS cnt FROM analytics_events GROUP BY event_type"
                ).fetchall()
            }
            lat_rows = self._conn.execute(
                """
                SELECT event_type, AVG(latency_ms) AS avg_ms, MIN(latency_ms) AS min_ms, MAX(latency_ms) AS max_ms
                FROM analytics_events
                WHERE latency_ms IS NOT NULL
                GROUP BY event_type
                """
            ).fetchall()
            latencies = {
                r["event_type"]: {
                    "avg_ms": round(r["avg_ms"], 2),
                    "min_ms": round(r["min_ms"], 2),
                    "max_ms": round(r["max_ms"], 2),
                }
                for r in lat_rows
            }
            recent = [
                {
                    "id": r["id"],
                    "event_type": r["event_type"],
                    "latency_ms": r["latency_ms"],
                    "payload": json.loads(r["payload_json"]),
                    "created_at": r["created_at"],
                }
                for r in self._conn.execute(
                    "SELECT * FROM analytics_events ORDER BY id DESC LIMIT ?", (limit_events,)
                ).fetchall()
            ]
            booking_counts = {
                r["state"]: r["cnt"]
                for r in self._conn.execute("SELECT state, COUNT(*) AS cnt FROM bookings GROUP BY state").fetchall()
            }
            return {
                "event_counts": counts,
                "latencies": latencies,
                "booking_outcomes": booking_counts,
                "recent_events": recent[:50],
            }

    def log_audit(self, actor: str, action: str, target_id: str | None = None, details: dict[str, Any] | None = None) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO audit_logs (actor, action, target_id, details_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (actor, action, target_id, json.dumps(details or {}), _utc_now()),
            )

    def list_audit_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "actor": r["actor"],
                    "action": r["action"],
                    "target_id": r["target_id"],
                    "details": json.loads(r["details_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    # ------------------------------------------------------------------ Single-use action tokens
    def create_action_token(self, token_hash: str, action: str, target_id: str, user_id: str, expires_at: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO action_tokens (token_hash, action, target_id, user_id, expires_at, used_at)
                VALUES (?, ?, ?, ?, ?, NULL)
                """,
                (token_hash, action, target_id, user_id, expires_at),
            )

    def consume_action_token(self, token_hash: str, expected_action: str, user_id: str) -> str | None:
        """Atomically verify & consume a single-use token; returns target_id or None."""
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT action, target_id, user_id, expires_at, used_at FROM action_tokens WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if not row or row["used_at"] is not None:
                return None
            if row["action"] != expected_action or row["user_id"] != user_id:
                return None
            if row["expires_at"] < now:
                return None
            cur = conn.execute(
                "UPDATE action_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
                (now, token_hash),
            )
            return row["target_id"] if cur.rowcount == 1 else None
