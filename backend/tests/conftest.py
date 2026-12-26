"""Shared clocks for dated, offline provider scenarios."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest


@pytest.fixture
def sample_show_clock(monkeypatch):
    """Exercise real cutoff logic on the morning of the sample screening."""
    morning = datetime(2026, 12, 18, 10, tzinfo=ZoneInfo("Asia/Dhaka"))

    class SampleDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return morning.astimezone().replace(tzinfo=None)
            return morning.astimezone(tz)

    monkeypatch.setattr("app.matcher.datetime", SampleDateTime)
