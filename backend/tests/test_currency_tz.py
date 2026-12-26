"""Tests for BDT/paisa integer currency arithmetic and Asia/Dhaka timezone cutoffs."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.currency import bdt_to_paisa, format_bdt, paisa_to_bdt, parse_bdt_to_paisa
from app.matcher import is_show_bookable_now
from app.models import Showtime


def test_bdt_paisa_conversions():
    assert bdt_to_paisa(400) == 40000
    assert bdt_to_paisa(1500) == 150000
    assert bdt_to_paisa("৳1,500") == 150000
    assert parse_bdt_to_paisa("Tk 450.50") == 45050
    assert parse_bdt_to_paisa("1,200 BDT") == 120000
    assert paisa_to_bdt(40000) == 400.0
    assert format_bdt(120000) == "৳1,200"
    assert format_bdt(45050) == "৳450.50"


@pytest.mark.parametrize("bad", ["", "-500", "৳-100", "free", "USD 15"])
def test_invalid_bdt_rejected(bad):
    with pytest.raises(ValueError):
        parse_bdt_to_paisa(bad)


def test_asia_dhaka_booking_cutoff():
    tz = ZoneInfo("Asia/Dhaka")
    show = Showtime(
        id="s1",
        movie_id="m1",
        venue_id="v1",
        date="2026-12-08",
        time="17:00",
        status="Selling",
        total_seats=72,
        available_seats=50,
        online_sales_cutoff_minutes=60,
    )
    # 15:30 Dhaka -> 90 min before show -> bookable
    assert is_show_bookable_now(show, tz, now=datetime(2026, 12, 8, 15, 30, tzinfo=tz)) is True
    # 16:15 Dhaka -> 45 min before show (< 60 min cutoff) -> closed
    assert is_show_bookable_now(show, tz, now=datetime(2026, 12, 8, 16, 15, tzinfo=tz)) is False
    # Zero available seats -> not bookable
    sold_out = show.model_copy(update={"available_seats": 0})
    assert is_show_bookable_now(sold_out, tz, now=datetime(2026, 12, 8, 12, 0, tzinfo=tz)) is False
