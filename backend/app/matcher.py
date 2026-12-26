"""Intelligent movie title & showtime matching with strict confidence safety."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from zoneinfo import ZoneInfo

from app.models import Movie, Showtime, Venue, WatchlistRecord

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_SPACE_RE = re.compile(r"\s+")
_ROMAN_MAP = {
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "v": "5",
    "vi": "6",
    "vii": "7",
    "viii": "8",
    "ix": "9",
    "x": "10",
}

# Confidence thresholds:
# >= 0.88: High-confidence match safe for automated workflows (within mode rules)
# 0.72 - 0.87: Uncertain / candidate match -> alert only, NEVER auto-purchase
AUTO_MATCH_CONFIDENCE_THRESHOLD = 0.88
CANDIDATE_MATCH_CONFIDENCE_THRESHOLD = 0.72


def normalize_title(title: str) -> str:
    """Normalize movie title: lowercase, strip punctuation, normalize roman numerals & spacing."""
    cleaned = _NON_ALNUM_RE.sub(" ", title.lower().replace("&", " and "))
    tokens = [_ROMAN_MAP.get(tok, tok) for tok in _SPACE_RE.sub(" ", cleaned).strip().split()]
    return " ".join(tokens)


@dataclass(slots=True)
class MovieMatchResult:
    movie: Movie
    confidence: float
    matched_query: str
    is_certain: bool
    reason: str


def score_title_pair(query: str, candidate: str) -> tuple[float, str]:
    nq = normalize_title(query)
    nc = normalize_title(candidate)
    if not nq or not nc:
        return 0.0, "empty title"
    if nq == nc:
        return 1.0, "exact normalized title match"

    # Subtitle handling: e.g. "Avengers: Doomsday" vs "Avengers Doomsday (IMAX)"
    q_tokens = set(nq.split())
    c_tokens = set(nc.split())
    if q_tokens and q_tokens == c_tokens:
        return 0.98, "exact token set match"

    # Prefix / whole-phrase containment (e.g. query matches main title with subtitle)
    if len(nq) >= 5 and (f" {nq} " in f" {nc} " or nc.startswith(nq + " ") or nc.endswith(" " + nq)):
        # Guard against matching a sequel/remake unintentionally unless high token overlap
        overlap = len(q_tokens & c_tokens) / max(len(c_tokens), 1)
        if overlap >= 0.65:
            return round(0.90 + 0.07 * overlap, 3), "high-overlap phrase match"
        return round(0.75 + 0.10 * overlap, 3), "partial subtitle phrase match (uncertain)"

    seq = SequenceMatcher(None, nq, nc).ratio()
    jaccard = len(q_tokens & c_tokens) / max(len(q_tokens | c_tokens), 1)
    blended = round(0.65 * seq + 0.35 * jaccard, 3)
    if blended >= AUTO_MATCH_CONFIDENCE_THRESHOLD:
        return blended, f"strong fuzzy match (seq={seq:.2f}, jaccard={jaccard:.2f})"
    if blended >= CANDIDATE_MATCH_CONFIDENCE_THRESHOLD:
        return blended, f"uncertain fuzzy match (seq={seq:.2f}, jaccard={jaccard:.2f})"
    return blended, "below threshold"


def match_movie_to_watchlist(watchlist: WatchlistRecord, movies: list[Movie]) -> MovieMatchResult | None:
    """Return best matching Movie for a watchlist, clearly tagging certainty."""
    queries = [watchlist.movie_title] + list(watchlist.alternative_titles)
    best: MovieMatchResult | None = None

    for movie in movies:
        candidates = [movie.title]
        if movie.title_bn:
            candidates.append(movie.title_bn)
        if movie.slug:
            candidates.append(movie.slug.replace("-", " "))

        for q in queries:
            for cand in candidates:
                score, reason = score_title_pair(q, cand)
                if score < CANDIDATE_MATCH_CONFIDENCE_THRESHOLD:
                    continue
                if best is None or score > best.confidence:
                    best = MovieMatchResult(
                        movie=movie,
                        confidence=score,
                        matched_query=q,
                        is_certain=score >= AUTO_MATCH_CONFIDENCE_THRESHOLD,
                        reason=reason,
                    )
    return best


def _parse_hhmm(raw: str) -> int | None:
    """Parse '19:30' or '7:30 PM' into minutes since midnight."""
    text = raw.strip().upper()
    m12 = re.fullmatch(r"(\d{1,2}):(\d{2})\s*(AM|PM)", text)
    if m12:
        hh, mm, mer = int(m12.group(1)), int(m12.group(2)), m12.group(3)
        if not (1 <= hh <= 12 and 0 <= mm <= 59):
            return None
        if mer == "AM":
            hh = 0 if hh == 12 else hh
        else:
            hh = 12 if hh == 12 else hh + 12
        return hh * 60 + mm
    m24 = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if m24:
        hh, mm = int(m24.group(1)), int(m24.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh * 60 + mm
    return None


def _time_matches_spec(show_time_hhmm: str, specs: list[str]) -> bool:
    """Match a showtime like '19:30' against specs like '19:30', '7:30 PM', '17:00-21:30', 'after 18:00', 'before 15:00'."""
    if not specs:
        return True
    show_min = _parse_hhmm(show_time_hhmm)
    if show_min is None:
        return False

    for spec in specs:
        s = spec.strip().lower()
        if not s or s == "any":
            return True
        if "-" in s and not s.startswith(("after", "before")):
            parts = s.split("-", 1)
            start = _parse_hhmm(parts[0])
            end = _parse_hhmm(parts[1])
            if start is not None and end is not None and start <= show_min <= end:
                return True
            continue
        if s.startswith("after "):
            bound = _parse_hhmm(s[6:])
            if bound is not None and show_min >= bound:
                return True
            continue
        if s.startswith("before "):
            bound = _parse_hhmm(s[7:])
            if bound is not None and show_min <= bound:
                return True
            continue
        exact = _parse_hhmm(s)
        if exact is not None and abs(show_min - exact) <= 15:
            return True
    return False


def _venue_matches(venue_id: str, venues_by_id: dict[str, Venue], preferred_branches: list[str]) -> bool:
    if not preferred_branches:
        return True
    venue = venues_by_id.get(venue_id)
    tokens = {venue_id.lower()}
    if venue:
        tokens.update(
            {
                venue.id.lower(),
                venue.short_code.lower(),
                venue.slug.lower(),
                venue.name.lower(),
                venue.city.lower(),
            }
        )
    for pref in preferred_branches:
        p = pref.strip().lower()
        if not p or p == "all":
            return True
        if p in tokens or (venue and (p in venue.name.lower() or p in venue.slug.lower())):
            return True
    return False


def is_show_bookable_now(show: Showtime, tz: ZoneInfo, now: datetime | None = None) -> bool:
    """Verify showtime is still open for online booking in Asia/Dhaka."""
    if show.status.lower() not in {"selling", "open", "available"}:
        return False
    if show.available_seats <= 0:
        return False
    current = now or datetime.now(tz)
    try:
        show_dt = datetime.strptime(f"{show.date} {show.time}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    except ValueError:
        return True
    cutoff = show.online_sales_cutoff_minutes if show.online_sales_cutoff_minutes is not None else 30
    remaining_min = (show_dt - current).total_seconds() / 60.0
    return remaining_min >= cutoff


@dataclass(slots=True)
class MatchedShowtime:
    show: Showtime
    priority_tier: int  # 0 = primary preferred, 1 = alternative time/branch
    match_reasons: list[str]


def match_showtimes_for_watchlist(
    watchlist: WatchlistRecord,
    movie: Movie,
    shows: list[Showtime],
    venues: list[Venue],
    tz: ZoneInfo,
    now: datetime | None = None,
) -> list[MatchedShowtime]:
    """Filter and rank bookable showtimes matching a watchlist's constraints."""
    venues_by_id = {v.id: v for v in venues}
    movie_shows = [s for s in shows if s.movie_id == movie.id and is_show_bookable_now(s, tz, now)]
    if not movie_shows:
        return []

    # Determine opening day from movie metadata or earliest available screening date
    earliest_date = min(s.date for s in movie_shows)
    opening_date = movie.local_release_date or movie.release_date or earliest_date
    if opening_date and len(opening_date) >= 10:
        opening_date = opening_date[:10]

    preferred_formats = {f.strip().upper() for f in watchlist.preferred_formats if f.strip()}
    results: list[MatchedShowtime] = []

    for show in movie_shows:
        if show.available_seats < watchlist.ticket_count:
            continue

        # Format check
        if preferred_formats and show.format.upper() not in preferred_formats:
            continue

        # Date check
        if watchlist.opening_day_only:
            target_open = opening_date if any(s.date == opening_date for s in movie_shows) else earliest_date
            if show.date != target_open:
                continue
        elif watchlist.preferred_dates:
            if show.date not in watchlist.preferred_dates:
                continue

        # Branch check
        in_preferred_branch = _venue_matches(show.venue_id, venues_by_id, watchlist.preferred_branches)
        if not in_preferred_branch and not watchlist.allow_alternative_branches:
            continue

        # Showtime window check
        in_preferred_time = _time_matches_spec(show.time, watchlist.preferred_showtimes)
        in_alt_time = (
            bool(watchlist.alternative_showtimes)
            and _time_matches_spec(show.time, watchlist.alternative_showtimes)
        )
        if watchlist.preferred_showtimes and not in_preferred_time and not in_alt_time:
            continue

        tier = 0 if (in_preferred_branch and in_preferred_time) else 1
        reasons: list[str] = []
        if in_preferred_branch:
            reasons.append("Preferred branch")
        else:
            reasons.append("Alternative branch")
        if watchlist.opening_day_only:
            reasons.append("Opening day")
        if in_preferred_time:
            reasons.append("Preferred showtime")
        elif in_alt_time:
            reasons.append("Alternative showtime")
        if preferred_formats:
            reasons.append(f"Format {show.format}")

        results.append(MatchedShowtime(show=show, priority_tier=tier, match_reasons=reasons))

    # Sort: primary tier first, then date, then earliest showtime (especially for first_available_screening)
    results.sort(key=lambda m: (m.priority_tier, m.show.date, m.show.time, -m.show.available_seats))
    if watchlist.first_available_screening and results:
        return results[:3]  # Keep top 3 earliest in case #1 fails seat constraints
    return results
