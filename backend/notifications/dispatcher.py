"""Deduplicated multi-channel notification dispatcher (zero shell interpolation)."""
from __future__ import annotations

import logging
import os

from app.config import Settings
from app.database import Database
from app.models import BookingRecord, WatchlistRecord
from notifications.telegram_bot import TelegramControlBot

logger = logging.getLogger("cinesniper.notifications")


def _safe_windows_beep() -> None:
    """Safe, shell-free audible alert on Windows."""
    if os.name != "nt":
        return
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        pass


class NotificationDispatcher:
    """Deduplicates and dispatches ticket alerts across configured channels."""

    def __init__(self, db: Database, settings: Settings, telegram: TelegramControlBot | None = None) -> None:
        self.db = db
        self.settings = settings
        self.telegram = telegram

    async def notify_booking(self, watchlist: WatchlistRecord, booking: BookingRecord) -> bool:
        dedup_key = f"booking:{booking.id}:{booking.state.value}"
        if self.db.was_notified(dedup_key):
            return False

        summary = (
            f"{'[SIMULATED] ' if booking.is_simulated else ''}"
            f"{booking.movie_title} @ {booking.venue_name} ({booking.show_date} {booking.show_time}) — "
            f"Seats: {', '.join(booking.seat_labels)} ({booking.total_price_display}) [{booking.state.value}]"
        )

        channels_used: list[str] = []
        if watchlist.notify_telegram and self.telegram and self.telegram.enabled:
            sent = await self.telegram.send_booking_alert(booking)
            if sent:
                channels_used.append("telegram")

        if watchlist.notify_desktop and self.settings.desktop_notifications:
            _safe_windows_beep()
            channels_used.append("desktop")

        channel_str = ",".join(channels_used) or "in_app"
        self.db.record_notification(
            dedup_key=dedup_key,
            channel=channel_str,
            summary=summary,
            watchlist_id=watchlist.id,
            booking_id=booking.id,
        )
        logger.info("Notification dispatched (%s): %s", channel_str, summary)
        return True
