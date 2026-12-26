"""Zero-bloat async Telegram Bot API control center using existing HTTPX client.

Security properties:
- Strict numeric user ID allowlist: unauthorized users are ALWAYS rejected and logged.
- Short-lived single-use SHA-256 hashed action tokens for sensitive callback actions.
- Outbound requests strictly verified against api.telegram.org allowlist.
- Sensitive values never logged (redacted via security.redaction).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import httpx

from app.database import Database
from app.models import BookingRecord, WatchlistCreate, WatchlistStatus, WatchlistUpdate
from security.network import assert_allowed_outbound_url
from security.redaction import redact_text

logger = logging.getLogger("cinesniper.telegram")


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class TelegramControlBot:
    """Optional mobile control center for CineSniper."""

    def __init__(
        self,
        bot_token: str,
        allowed_user_ids: set[int],
        db: Database,
        get_runtime_snapshot: Callable[[], dict[str, Any]],
        on_start_monitor: Callable[[], None],
        on_stop_monitor: Callable[[], Any],
        on_emergency_stop: Callable[[str], None],
        on_cancel_booking: Callable[[str, str], BookingRecord | None],
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.bot_token = bot_token.strip()
        self.allowed_user_ids = set(allowed_user_ids)
        self.db = db
        self.get_runtime_snapshot = get_runtime_snapshot
        self.on_start_monitor = on_start_monitor
        self.on_stop_monitor = on_stop_monitor
        self.on_emergency_stop = on_emergency_stop
        self.on_cancel_booking = on_cancel_booking
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=10.0))
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._offset = 0

    @property
    def enabled(self) -> bool:
        return bool(self.bot_token) and bool(self.allowed_user_ids)

    def _api_url(self, method: str) -> str:
        return assert_allowed_outbound_url(f"https://api.telegram.org/bot{self.bot_token}/{method}")

    def is_authorized(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self.allowed_user_ids

    def issue_action_token(self, action: str, target_id: str, user_id: int, ttl_seconds: int = 300) -> str:
        raw = secrets.token_urlsafe(12)
        expires = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat()
        self.db.create_action_token(_hash_token(raw), action, target_id, str(user_id), expires)
        return raw

    async def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        if not self.enabled:
            return False
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": redact_text(text)[:4000],
            "disable_web_page_preview": True,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            resp = await self._client.post(self._api_url("sendMessage"), json=payload)
            return resp.status_code == 200
        except Exception as exc:
            logger.warning("Telegram sendMessage failed: %s", type(exc).__name__)
            return False

    async def send_booking_alert(self, booking: BookingRecord) -> bool:
        if not self.enabled:
            return False
        sim_banner = "[SIMULATED DRY-RUN]\n" if booking.is_simulated else ""
        seats = ", ".join(booking.seat_labels) if booking.seat_labels else "None"
        text = (
            f"{sim_banner}TICKETS AVAILABLE\n\n"
            f"{booking.movie_title}\n"
            f"Branch: {booking.venue_name}\n"
            f"Date: {booking.show_date}\n"
            f"Showtime: {booking.show_time} ({booking.show_format})\n"
            f"Recommended seats: {seats}\n"
            f"Tickets: {booking.ticket_count}\n"
            f"Total: {booking.total_price_display}\n\n"
            f"Status: {booking.state.value}"
        )
        ok_any = False
        for uid in self.allowed_user_ids:
            cancel_tok = self.issue_action_token("cancel_booking", booking.id, uid, ttl_seconds=900)
            markup = {
                "inline_keyboard": [
                    [{"text": "Open official checkout", "url": booking.checkout_url}],
                    [{"text": "Cancel booking", "callback_data": f"cancel:{cancel_tok}"}],
                ]
            }
            if await self.send_message(uid, text, reply_markup=markup):
                ok_any = True
        return ok_any

    async def handle_command(self, user_id: int, text: str) -> str:
        """Process an incoming Telegram command with strict authorization enforcement."""
        if not self.is_authorized(user_id):
            self.db.log_audit(f"telegram:{user_id}", "unauthorized_telegram_command", None, {"cmd": text[:40]})
            return "Access denied. This CineSniper bot is restricted to explicitly authorized user IDs."

        parts = text.strip().split(maxsplit=1)
        cmd = parts[0].split("@")[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        snap = self.get_runtime_snapshot()

        if cmd in {"/start", "/help"}:
            return (
                "CineSniper Control Center\n"
                "Commands:\n"
                "/status — Monitoring & engine status\n"
                "/movies — Now showing & upcoming catalogue\n"
                "/watch <movie> | <branch> | <tickets> | <budget_bdt> — Quick-add watchlist\n"
                "/watchlist — List active watchlists\n"
                "/seats <booking_id> — View selected seats\n"
                "/bookings — Recent booking workflows\n"
                "/pause — Pause monitoring\n"
                "/resume — Resume monitoring\n"
                "/cancel <booking_id> — Cancel a booking workflow\n"
                "/settings — Safety limits & provider info\n"
                "/health — Circuit breaker & latency metrics\n"
                "/stopall — EMERGENCY STOP all booking workflows"
            )

        if cmd == "/status":
            counts = snap.get("catalogue_counts", {})
            return (
                f"Status: {'RUNNING' if snap.get('running') else 'STOPPED'}\n"
                f"Provider: {snap.get('provider', {}).get('display_name')}\n"
                f"Emergency stop: {'ACTIVE' if snap.get('emergency_stop') else 'Off'}\n"
                f"Polls: {snap.get('total_polls')} | Shows: {counts.get('shows', 0)} | Movies: {counts.get('movies', 0)}\n"
                f"Last latency: {snap.get('last_provider_latency_ms')} ms (provider), "
                f"{snap.get('last_processing_latency_ms')} ms (internal)"
            )

        if cmd == "/movies":
            movies = snap.get("movies_preview", [])
            if not movies:
                return "No movies cached yet. Run a poll first."
            lines = ["Now Showing / Upcoming:"]
            for m in movies[:15]:
                tag = "NOW" if m.get("is_now_showing") else "SOON"
                lines.append(f"[{tag}] {m.get('title')} ({m.get('local_release_date') or 'TBA'})")
            return "\n".join(lines)

        if cmd == "/watch":
            if not arg:
                return "Usage: /watch Avengers: Doomsday | Finlay Square | 2 | 1500"
            segs = [s.strip() for s in arg.split("|")]
            title = segs[0]
            branches = [segs[1]] if len(segs) > 1 and segs[1] else []
            tickets = int(segs[2]) if len(segs) > 2 and segs[2].isdigit() else 2
            budget = int(segs[3]) if len(segs) > 3 and segs[3].isdigit() else 1500
            wl = self.db.create_watchlist(
                WatchlistCreate(
                    movie_title=title,
                    preferred_branches=branches,
                    ticket_count=max(1, min(10, tickets)),
                    max_total_budget_bdt=max(100, budget),
                )
            )
            self.db.log_audit(f"telegram:{user_id}", "watchlist_created", wl.id, {"movie": title})
            return f"Watchlist created ({wl.id[:8]}): {wl.movie_title} | Branches: {', '.join(branches) or 'Any'} | {wl.ticket_count} tickets | Max ৳{wl.max_total_budget_bdt:,}"

        if cmd == "/watchlist":
            items = self.db.list_watchlists()
            if not items:
                return "No watchlists configured."
            lines = ["Watchlists:"]
            for w in items[:15]:
                lines.append(
                    f"- [{w.status.value.upper()}] {w.movie_title} ({w.ticket_count}x, max ৳{w.max_total_budget_bdt:,}, {w.booking_mode.value})"
                )
            return "\n".join(lines)

        if cmd == "/bookings":
            items = self.db.list_bookings(limit=10)
            if not items:
                return "No booking workflows recorded yet."
            lines = ["Recent Bookings:"]
            for b in items:
                sim = "[SIM] " if b.is_simulated else ""
                lines.append(
                    f"- {sim}{b.id[:8]} | {b.movie_title} @ {b.venue_name} ({b.show_date} {b.show_time}) | "
                    f"{','.join(b.seat_labels)} | {b.total_price_display} | {b.state.value}"
                )
            return "\n".join(lines)

        if cmd == "/seats":
            if not arg:
                items = self.db.list_bookings(limit=1)
                if not items:
                    return "No bookings yet. Usage: /seats <booking_id_prefix>"
                b = items[0]
            else:
                matches = [x for x in self.db.list_bookings(limit=50) if x.id.startswith(arg)]
                if not matches:
                    return f"No booking found matching '{arg}'."
                b = matches[0]
            return (
                f"Booking {b.id[:8]} — {b.movie_title}\n"
                f"Seats: {', '.join(b.seat_labels) or 'None'} ({b.seat_category})\n"
                f"Total: {b.total_price_display}\n"
                f"Checkout: {b.checkout_url}"
            )

        if cmd == "/pause":
            res = self.on_stop_monitor()
            if asyncio.iscoroutine(res):
                await res
            for w in self.db.list_watchlists(status=WatchlistStatus.ACTIVE):
                self.db.update_watchlist(w.id, WatchlistUpdate(status=WatchlistStatus.PAUSED))
            return "Monitoring paused."

        if cmd == "/resume":
            for w in self.db.list_watchlists(status=WatchlistStatus.PAUSED):
                self.db.update_watchlist(w.id, WatchlistUpdate(status=WatchlistStatus.ACTIVE))
            self.on_start_monitor()
            return "Monitoring resumed."

        if cmd == "/cancel":
            if not arg:
                return "Usage: /cancel <booking_id_prefix>"
            matches = [x for x in self.db.list_bookings(limit=50) if x.id.startswith(arg)]
            if not matches:
                return f"No booking found matching '{arg}'."
            b = self.on_cancel_booking(matches[0].id, f"telegram:{user_id}")
            return f"Booking {matches[0].id[:8]} state: {b.state.value if b else 'not found'}"

        if cmd == "/settings":
            return (
                f"Provider: {snap.get('provider', {}).get('provider_id')}\n"
                f"Unattended auto-purchase: {snap.get('provider', {}).get('supports_unattended_auto_purchase')}\n"
                f"Emergency stop: {snap.get('emergency_stop')}\n"
                f"Timezone: Asia/Dhaka"
            )

        if cmd == "/health":
            cb = snap.get("circuit_breaker", {})
            return (
                f"Circuit breaker: {cb.get('state')} (failures={cb.get('consecutive_failures')})\n"
                f"Schema drift: {snap.get('schema_drift_detected')}\n"
                f"Auth expired: {snap.get('auth_expired')}\n"
                f"Errors: {snap.get('total_errors')} | Last error: {snap.get('last_error') or 'None'}"
            )

        if cmd == "/stopall":
            self.on_emergency_stop(f"telegram:{user_id}")
            res = self.on_stop_monitor()
            if asyncio.iscoroutine(res):
                await res
            return "EMERGENCY STOP ACTIVATED. Monitoring stopped and all automated bookings halted."

        return f"Unknown command: {cmd}. Send /help for available commands."

    async def handle_callback(self, user_id: int, callback_data: str) -> str:
        if not self.is_authorized(user_id):
            self.db.log_audit(f"telegram:{user_id}", "unauthorized_telegram_callback", None, {})
            return "Access denied."
        if callback_data.startswith("cancel:"):
            raw_token = callback_data.split(":", 1)[1]
            booking_id = self.db.consume_action_token(_hash_token(raw_token), "cancel_booking", str(user_id))
            if not booking_id:
                return "Action link expired or already used."
            rec = self.on_cancel_booking(booking_id, f"telegram:{user_id}")
            return f"Booking {booking_id[:8]} -> {rec.state.value if rec else 'not found'}"
        return "Unsupported callback action."

    def start(self) -> None:
        if not self.enabled or self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._poll_updates(), name="cinesniper-telegram")
        logger.info("Telegram control bot polling started (authorized users: %d)", len(self.allowed_user_ids))

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._owns_client:
            await self._client.aclose()

    async def _poll_updates(self) -> None:
        while self._running:
            try:
                resp = await self._client.get(
                    self._api_url("getUpdates"),
                    params={"timeout": 20, "offset": self._offset, "allowed_updates": '["message","callback_query"]'},
                )
                if resp.status_code != 200:
                    await asyncio.sleep(5)
                    continue
                payload = resp.json()
                for upd in payload.get("result") or []:
                    self._offset = max(self._offset, int(upd["update_id"]) + 1)
                    if "message" in upd and "text" in upd["message"]:
                        msg = upd["message"]
                        uid = int(msg.get("from", {}).get("id", 0))
                        chat_id = int(msg["chat"]["id"])
                        reply = await self.handle_command(uid, msg["text"])
                        await self.send_message(chat_id, reply)
                    elif "callback_query" in upd:
                        cq = upd["callback_query"]
                        uid = int(cq.get("from", {}).get("id", 0))
                        chat_id = int(cq.get("message", {}).get("chat", {}).get("id", uid))
                        reply = await self.handle_callback(uid, cq.get("data", ""))
                        await self.send_message(chat_id, reply)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Telegram poll error: %s", type(exc).__name__)
                await asyncio.sleep(5)
