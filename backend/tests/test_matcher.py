"""Tests for intelligent movie title matching and showtime filtering."""
from datetime import datetime
from zoneinfo import ZoneInfo

from app.matcher import match_movie_to_watchlist, match_showtimes_for_watchlist, normalize_title
from app.models import Movie, Showtime, Venue, WatchlistRecord


def _wl(**kwargs) -> WatchlistRecord:
    base = dict(
        id="wl-1",
        movie_title="Avengers: Doomsday",
        created_at="2026-12-01T00:00:00Z",
        updated_at="2026-12-01T00:00:00Z",
    )
    base.update(kwargs)
    return WatchlistRecord(**base)


def test_normalize_title_handles_punctuation_case_romans():
    assert normalize_title("Dune: Part III") == normalize_title("dune part 3")
    assert normalize_title("Avengers: Doomsday!") == "avengers doomsday"
    assert normalize_title("Minions & Monsters") == "minions and monsters"


def test_movie_matching_exact_alias_and_uncertain():
    movies = [
        Movie(id="m1", title="Avengers: Doomsday", slug="avengers-doomsday", local_release_date="2026-12-18"),
        Movie(id="m2", title="Avengers Endgame: Encore", slug="avengers-endgame-encore"),
        Movie(id="m3", title="Dune: Part Three", slug="dune-part-three"),
    ]
    # Exact with different punctuation
    res = match_movie_to_watchlist(_wl(movie_title="avengers doomsday"), movies)
    assert res is not None and res.movie.id == "m1" and res.is_certain is True

    # Alternative title match
    res_alt = match_movie_to_watchlist(_wl(movie_title="Marvel 5", alternative_titles=["Avengers Doomsday"]), movies)
    assert res_alt is not None and res_alt.movie.id == "m1" and res_alt.is_certain is True

    # Ambiguous query must NOT be marked certain
    res_uncertain = match_movie_to_watchlist(_wl(movie_title="Avengers"), movies)
    if res_uncertain is not None:
        assert res_uncertain.is_certain is False


def test_showtime_filtering_branch_opening_day_time_format():
    tz = ZoneInfo("Asia/Dhaka")
    now = datetime(2026, 12, 18, 10, 0, tzinfo=tz)
    venues = [
        Venue(id="v-fls", short_code="FLS", slug="finlay-square-chattogram", name="Finlay Square, Chattogram", city="Chittagong"),
        Venue(id="v-bsc", short_code="BSC", slug="bashundhara-city", name="Bashundhara City", city="Dhaka"),
    ]
    movie = Movie(id="m1", title="Avengers: Doomsday", slug="avengers-doomsday", local_release_date="2026-12-18")
    shows = [
        Showtime(id="s1", movie_id="m1", venue_id="v-fls", date="2026-12-18", time="14:00", format="2D", available_seats=50),
        Showtime(id="s2", movie_id="m1", venue_id="v-fls", date="2026-12-18", time="19:30", format="2D", available_seats=50),
        Showtime(id="s3", movie_id="m1", venue_id="v-fls", date="2026-12-19", time="19:30", format="2D", available_seats=50),
        Showtime(id="s4", movie_id="m1", venue_id="v-bsc", date="2026-12-18", time="19:30", format="3D", available_seats=50),
    ]

    wl = _wl(
        preferred_branches=["Finlay Square"],
        allow_alternative_branches=False,
        opening_day_only=True,
        preferred_showtimes=["18:00-21:00"],
        alternative_showtimes=["13:00-15:00"],
        preferred_formats=["2D"],
        ticket_count=2,
    )
    matched = match_showtimes_for_watchlist(wl, movie, shows, venues, tz, now=now)
    assert [m.show.id for m in matched] == ["s2", "s1"]
    assert matched[0].priority_tier == 0  # preferred time
    assert matched[1].priority_tier == 1  # alternative time
