"""Real measured benchmarks for CineSniper — NEVER fabricates numbers.

Measures:
1. Live STAR Cineplex API read latency (venues, movies, shows, single seat map)
2. Internal critical-path processing latency (movie match -> showtime match -> seat evaluation -> booking prep)
3. Idle & active process memory (RSS MB) and CPU usage via psutil
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

import psutil

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import Settings
from app.database import Database
from app.matcher import match_movie_to_watchlist, match_showtimes_for_watchlist
from app.models import BookingMode, SeatPreferences, WatchlistCreate
from booking.orchestrator import BookingOrchestrator
from providers.dry_run import DryRunProvider
from providers.star_cineplex import StarCineplexProvider
from seats.engine import recommend_seats


async def run_benchmarks() -> dict:
    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)
    mem_start_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    # 1. Measure real live STAR Cineplex API latency (3 respectful calls with connection reuse)
    settings_live = Settings(provider="live", auto_start_monitor=False)
    live = StarCineplexProvider(settings_live)
    live_metrics: dict[str, object] = {}
    try:
        t0 = time.perf_counter()
        venues = await live.fetch_venues()
        t_venues = round((time.perf_counter() - t0) * 1000, 2)

        t0 = time.perf_counter()
        movies = await live.fetch_movies()
        t_movies = round((time.perf_counter() - t0) * 1000, 2)

        show_latencies = []
        shows = []
        for _ in range(3):
            t0 = time.perf_counter()
            shows, _, _, _ = await live.fetch_shows()
            show_latencies.append(round((time.perf_counter() - t0) * 1000, 2))

        seat_ms = None
        seat_count = 0
        if shows:
            target = next((s for s in shows if s.available_seats > 0), shows[0])
            t0 = time.perf_counter()
            smap = await live.fetch_seat_map(target.id, {p.category: p.price_paisa for p in target.pricing})
            seat_ms = round((time.perf_counter() - t0) * 1000, 2)
            seat_count = len(smap.seats)

        live_metrics = {
            "reachable": True,
            "venues_count": len(venues),
            "venues_ms": t_venues,
            "movies_count": len(movies),
            "movies_ms": t_movies,
            "shows_count": len(shows),
            "shows_ms_samples": show_latencies,
            "shows_ms_median": round(statistics.median(show_latencies), 2),
            "seat_map_ms": seat_ms,
            "seat_map_seats": seat_count,
        }
    except Exception as exc:
        live_metrics = {"reachable": False, "error": str(exc)}
    finally:
        await live.close()

    # 2. Measure internal critical path (100 iterations on deterministic fixture)
    fixture_path = REPO_ROOT / "fixtures" / "star_cineplex_sample.json"
    dry = DryRunProvider(fixture_path)
    venues_d = await dry.fetch_venues()
    movies_d = await dry.fetch_movies()
    shows_d, _, _, _ = await dry.fetch_shows()
    seat_map_d = await dry.fetch_seat_map(shows_d[0].id)

    with tempfile.TemporaryDirectory() as td:
        db = Database(Path(td) / "bench.db")
        wl = db.create_watchlist(
            WatchlistCreate(
                movie_title="Avengers: Doomsday",
                preferred_branches=["Finlay Square"],
                ticket_count=2,
                max_total_budget_bdt=1500,
                booking_mode=BookingMode.ASSISTED_BOOKING,
            )
        )
        crit_samples = []
        for _ in range(100):
            t0 = time.perf_counter()
            m = match_movie_to_watchlist(wl, movies_d)
            assert m is not None
            ms = match_showtimes_for_watchlist(wl, m.movie, shows_d, venues_d, settings_live.tz)
            recs = recommend_seats(
                seat_map_d,
                SeatPreferences(ticket_count=2, max_total_budget_paisa=150000, require_adjacent=True),
                max_results=5,
            )
            assert recs
            crit_samples.append((time.perf_counter() - t0) * 1000)

        # Measure full booking orchestrator DB persistence latency
        orch = BookingOrchestrator(db, dry, Settings(provider="dry_run", db_path=str(Path(td) / "bench.db")))
        t0 = time.perf_counter()
        rec = await orch.process_matched_showtime(wl, movies_d[0], venues_d[0], shows_d[0])
        orch_ms = round((time.perf_counter() - t0) * 1000, 2)
        assert rec is not None
        db.close()

    mem_end_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    cpu_pct = proc.cpu_percent(interval=0.1)

    result = {
        "live_provider": live_metrics,
        "internal_critical_path_ms": {
            "iterations": len(crit_samples),
            "min": round(min(crit_samples), 3),
            "median": round(statistics.median(crit_samples), 3),
            "p95": round(sorted(crit_samples)[int(0.95 * len(crit_samples)) - 1], 3),
            "max": round(max(crit_samples), 3),
        },
        "orchestrator_end_to_end_db_ms": orch_ms,
        "process_memory_rss_mb": {
            "start": mem_start_mb,
            "after_benchmark": mem_end_mb,
        },
        "cpu_percent_sample": cpu_pct,
    }
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    asyncio.run(run_benchmarks())
