"""Deterministic geometry-aware seat intelligence & recommendation engine.

Understands real STAR Cineplex auditorium layouts:
- Screen-to-back row ordering (accounts for reverse_row_order & section_bands)
- Irregular row lengths & missing seat positions
- Authoritative aisles (seats separated by an aisle are NEVER considered adjacent)
- Multi-tier categories, pricing in integer paisa, budget enforcement
- Wheelchair accessibility restrictions, couple seats, locked/booked seats
- Configurable scoring weights with human-readable explanations
"""
from __future__ import annotations

from collections import defaultdict

from app.currency import format_bdt
from app.models import (
    Seat,
    SeatMap,
    SeatPreferences,
    SeatRecommendation,
    SeatStatus,
)

CATEGORY_QUALITY_RANK: dict[str, float] = {
    "regular": 0.55,
    "premium": 0.80,
    "semi-recliner": 0.88,
    "lounger": 0.90,
    "recliner": 0.94,
    "vip": 0.96,
    "royal": 1.00,
}


def ordered_rows_screen_to_back(seat_map: SeatMap) -> list[str]:
    """Return auditorium rows ordered from closest-to-screen (index 0) to back (index N-1).

    Verified live on STAR Cineplex Finlay Square (Dec 8, 2026):
    When `section_bands` lists rows from back-to-front (e.g. H..A) with `reverse_row_order=True`,
    Row A renders closest to the screen and Row H is furthest back.
    """
    present = {s.row.upper() for s in seat_map.seats}
    if not present:
        return []

    if seat_map.section_bands:
        band_rows: list[str] = []
        for band in seat_map.section_bands:
            for r in band.rows:
                ru = r.upper()
                if ru in present and ru not in band_rows:
                    band_rows.append(ru)
        if seat_map.reverse_row_order:
            band_rows.reverse()
        # Insert any row omitted by section_bands into its natural alphabetic screen-to-back position
        missing = sorted(present - set(band_rows), key=lambda r: (len(r), r))
        for m in missing:
            inserted = False
            for idx, existing in enumerate(band_rows):
                if (len(m), m) < (len(existing), existing):
                    band_rows.insert(idx, m)
                    inserted = True
                    break
            if not inserted:
                band_rows.append(m)
        return band_rows

    rows = sorted(present, key=lambda r: (len(r), r))
    if seat_map.reverse_row_order:
        # Standard alphabetic rows A..H with reverseRowOrder=True on STAR Cineplex still render A nearest screen
        return rows
    return rows


def _are_seats_truly_adjacent(left: Seat, right: Seat, aisle_after_cols: set[int]) -> bool:
    """Two seats in the same row are adjacent iff columns are consecutive AND no aisle divides them."""
    if left.row != right.row:
        return False
    low, high = (left.column, right.column) if left.column <= right.column else (right.column, left.column)
    if high - low != 1:
        return False
    if low in aisle_after_cols:
        return False
    return True


def _row_contiguous_runs(row_seats: list[Seat], aisle_after_cols: set[int]) -> list[list[Seat]]:
    """Split a row's eligible available seats into truly contiguous blocks (breaking at gaps, sold seats, or aisles)."""
    if not row_seats:
        return []
    ordered = sorted(row_seats, key=lambda s: s.column)
    runs: list[list[Seat]] = [[ordered[0]]]
    for seat in ordered[1:]:
        if _are_seats_truly_adjacent(runs[-1][-1], seat, aisle_after_cols):
            runs[-1].append(seat)
        else:
            runs.append([seat])
    return runs


def _vertical_viewing_score(row_idx: int, total_rows: int, ideal_ratio: float) -> float:
    """Bell-like curve peaking at ideal_ratio (default 0.62 from screen); front row heavily penalized."""
    if total_rows <= 1:
        return 1.0
    depth = row_idx / (total_rows - 1)  # 0.0 = front row (screen), 1.0 = back row
    if row_idx == 0 and total_rows >= 4:
        # Front row neck strain penalty — never equal to middle rows
        return 0.15
    if row_idx == 1 and total_rows >= 6:
        return 0.42
    dist = abs(depth - ideal_ratio)
    return max(0.10, round(1.0 - (dist / 0.65) ** 1.35, 4))


def _horizontal_center_score(group: list[Seat], hall_min_col: int, hall_max_col: int) -> float:
    """Score horizontal centrality relative to the full auditorium screen axis."""
    if hall_max_col <= hall_min_col:
        return 1.0
    hall_center = (hall_min_col + hall_max_col) / 2.0
    half_span = max((hall_max_col - hall_min_col) / 2.0, 1.0)
    group_center = sum(s.column for s in group) / len(group)
    norm_dist = min(1.0, abs(group_center - hall_center) / half_span)
    return max(0.05, round(1.0 - norm_dist**1.2, 4))


def _effective_price(seat: Seat, pricing: dict[str, int]) -> int:
    if seat.price_paisa > 0:
        return seat.price_paisa
    return pricing.get(seat.category.lower(), 0)


def recommend_seats(
    seat_map: SeatMap,
    prefs: SeatPreferences,
    max_results: int = 5,
) -> list[SeatRecommendation]:
    """Deterministically rank optimal seat groups respecting geometry, constraints, and budget."""
    if not seat_map.seats or not seat_map.online_sales_open:
        return []

    rows_order = ordered_rows_screen_to_back(seat_map)
    row_index_map = {r: idx for idx, r in enumerate(rows_order)}
    total_rows = len(rows_order)

    all_cols = [s.column for s in seat_map.seats]
    hall_min_col, hall_max_col = min(all_cols), max(all_cols)
    aisle_cols = set(seat_map.aisle_layout.aisle_after_columns)

    prohibited_rows = {r.strip().upper() for r in prefs.prohibited_rows if r.strip()}
    preferred_rows = {r.strip().upper() for r in prefs.preferred_rows if r.strip()}
    preferred_cats = {c.strip().lower() for c in prefs.preferred_categories if c.strip()}
    preferred_seat_ids = {s.strip().upper() for s in prefs.preferred_seats if s.strip()}

    # Filter individually eligible seats (mandatory hard constraints)
    eligible_by_row: dict[str, list[Seat]] = defaultdict(list)
    all_eligible: list[Seat] = []

    for seat in seat_map.seats:
        if seat.status != SeatStatus.AVAILABLE:
            continue
        if seat.row.upper() in prohibited_rows:
            continue
        if seat.wheelchair and not prefs.allow_wheelchair:
            continue
        # If preferred categories specified and alternatives disallowed, enforce strictly
        if preferred_cats and not prefs.allow_alternatives and seat.category.lower() not in preferred_cats:
            continue
        # If preferred rows specified and alternatives disallowed, enforce strictly
        if preferred_rows and not prefs.allow_alternatives and seat.row.upper() not in preferred_rows:
            continue
        # If preferred individual seats specified and alternatives disallowed, enforce strictly
        if preferred_seat_ids and not prefs.allow_alternatives:
            if seat.seat_id.upper() not in preferred_seat_ids and seat.label.upper() not in preferred_seat_ids:
                continue

        price = _effective_price(seat, seat_map.pricing)
        enriched = seat if seat.price_paisa == price else seat.model_copy(update={"price_paisa": price})
        eligible_by_row[enriched.row.upper()].append(enriched)
        all_eligible.append(enriched)

    if len(all_eligible) < prefs.ticket_count:
        return []

    # Generate candidate groups
    candidates: list[tuple[list[Seat], bool]] = []  # (seats, is_adjacent)

    # 1. Exact preferred individual seats if all available
    if preferred_seat_ids and len(preferred_seat_ids) == prefs.ticket_count:
        matched_exact = [
            s for s in all_eligible if s.seat_id.upper() in preferred_seat_ids or s.label.upper() in preferred_seat_ids
        ]
        if len(matched_exact) == prefs.ticket_count:
            matched_exact.sort(key=lambda s: (row_index_map.get(s.row.upper(), 0), s.column))
            is_adj = all(
                _are_seats_truly_adjacent(matched_exact[i], matched_exact[i + 1], aisle_cols)
                for i in range(len(matched_exact) - 1)
            )
            if is_adj or not prefs.require_adjacent:
                candidates.append((matched_exact, is_adj))

    # 2. Adjacent contiguous windows within each row (breaking at aisles & gaps)
    for row_name, seats in eligible_by_row.items():
        # Group by same category inside contiguous runs first, plus cross-category contiguous if needed
        runs = _row_contiguous_runs(seats, aisle_cols)
        for run in runs:
            if len(run) < prefs.ticket_count:
                continue
            for i in range(len(run) - prefs.ticket_count + 1):
                window = run[i : i + prefs.ticket_count]
                candidates.append((window, True))

    # 3. Non-adjacent fallback ONLY if permitted (require_adjacent=False OR (no adjacent found & allow_alternatives & not require_adjacent))
    if not prefs.require_adjacent and len(candidates) < max_results:
        # Pick best individual seats sorted by geometry score
        scored_singles = sorted(
            all_eligible,
            key=lambda s: (
                _vertical_viewing_score(row_index_map.get(s.row.upper(), 0), total_rows, prefs.ideal_depth_ratio)
                + _horizontal_center_score([s], hall_min_col, hall_max_col)
            ),
            reverse=True,
        )
        if len(scored_singles) >= prefs.ticket_count:
            fallback_group = sorted(
                scored_singles[: prefs.ticket_count],
                key=lambda s: (row_index_map.get(s.row.upper(), 0), s.column),
            )
            candidates.append((fallback_group, False))

    # Deduplicate candidate groups by seat_id tuple & enforce budget hard constraint
    seen_keys: set[tuple[str, ...]] = set()
    scored: list[SeatRecommendation] = []
    w = prefs.weights
    w_sum = max(w.horizontal_center + w.vertical_distance + w.adjacency + w.user_preference + w.category_value, 1e-6)

    for group, is_adj in candidates:
        key = tuple(s.seat_id for s in group)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        if prefs.require_adjacent and not is_adj:
            continue

        total_paisa = sum(s.price_paisa for s in group)
        if prefs.max_total_budget_paisa is not None and total_paisa > prefs.max_total_budget_paisa:
            continue

        row_name = group[0].row.upper()
        r_idx = row_index_map.get(row_name, 0)

        h_score = _horizontal_center_score(group, hall_min_col, hall_max_col)
        v_score = _vertical_viewing_score(r_idx, total_rows, prefs.ideal_depth_ratio)
        adj_score = 1.0 if is_adj else 0.25

        # User preference alignment
        pref_points = 0.5
        is_pref_match = False
        cats = {s.category.lower() for s in group}
        if preferred_seat_ids:
            hits = sum(1 for s in group if s.seat_id.upper() in preferred_seat_ids or s.label.upper() in preferred_seat_ids)
            if hits == len(group):
                pref_points = 1.0
                is_pref_match = True
            elif hits > 0:
                pref_points = 0.75
        if preferred_rows:
            if all(s.row.upper() in preferred_rows for s in group):
                pref_points = max(pref_points, 0.95)
                is_pref_match = True
            else:
                pref_points = min(pref_points, 0.35)
        if preferred_cats:
            if cats.issubset(preferred_cats):
                pref_points = max(pref_points, 0.90)
                is_pref_match = True
            else:
                pref_points = min(pref_points, 0.30)
        if prefs.prefer_couple_seats and all(s.couple_seat for s in group):
            pref_points = min(1.0, pref_points + 0.20)
            is_pref_match = True

        # Category quality & budget efficiency
        cat_quality = sum(CATEGORY_QUALITY_RANK.get(s.category.lower(), 0.7) for s in group) / len(group)
        if len(cats) > 1:
            cat_quality *= 0.85  # Slight penalty for mixing categories inside one group
        if prefs.max_total_budget_paisa and prefs.max_total_budget_paisa > 0:
            headroom = max(0.0, 1.0 - (total_paisa / prefs.max_total_budget_paisa))
            cat_score = round(min(1.0, 0.80 * cat_quality + 0.20 * (0.5 + 0.5 * headroom)), 4)
        else:
            cat_score = round(cat_quality, 4)

        total_score = round(
            (
                w.horizontal_center * h_score
                + w.vertical_distance * v_score
                + w.adjacency * adj_score
                + w.user_preference * pref_points
                + w.category_value * cat_score
            )
            / w_sum
            * 100.0,
            2,
        )

        # Build human-readable reasons
        reasons: list[str] = []
        if is_adj and len(group) > 1:
            reasons.append("Adjacent seats (no aisle split)")
        elif len(group) == 1:
            reasons.append("Single optimal seat")
        else:
            reasons.append("Split seats (permitted by preferences)")

        if h_score >= 0.85:
            reasons.append("Near horizontal center of screen")
        elif h_score >= 0.65:
            reasons.append("Balanced horizontal viewing angle")

        if v_score >= 0.85:
            reasons.append("Ideal vertical viewing distance")
        elif v_score >= 0.65:
            reasons.append("Comfortable viewing row")
        elif r_idx == 0:
            reasons.append("Front row (penalized; best remaining option)")

        if preferred_rows and all(s.row.upper() in preferred_rows for s in group):
            reasons.append(f"Matches preferred row {row_name}")
        if preferred_cats and cats.issubset(preferred_cats):
            reasons.append(f"Matches preferred category ({', '.join(sorted(cats))})")
        if prefs.prefer_couple_seats and all(s.couple_seat for s in group):
            reasons.append("Couple seating")
        if prefs.max_total_budget_paisa is not None:
            reasons.append(f"Within budget ({format_bdt(total_paisa)} <= {format_bdt(prefs.max_total_budget_paisa)})")

        primary_cat = group[0].category if len(cats) == 1 else "mixed"
        scored.append(
            SeatRecommendation(
                rank=0,
                seats=group,
                seat_labels=[s.label for s in group],
                row=row_name if len({s.row for s in group}) == 1 else "MULTI",
                category=primary_cat,
                total_price_paisa=total_paisa,
                total_price_display=format_bdt(total_paisa),
                score=total_score,
                is_adjacent=is_adj,
                is_preferred_match=is_pref_match,
                reasons=reasons,
                score_breakdown={
                    "horizontal_center": round(h_score * 100, 1),
                    "vertical_distance": round(v_score * 100, 1),
                    "adjacency": round(adj_score * 100, 1),
                    "user_preference": round(pref_points * 100, 1),
                    "category_value": round(cat_score * 100, 1),
                },
            )
        )

    # Deterministic tie-breaking: score desc, total price asc, seat labels asc
    scored.sort(key=lambda r: (-r.score, r.total_price_paisa, r.seat_labels))

    top = scored[:max_results]
    for idx, rec in enumerate(top, start=1):
        rec.rank = idx
    return top


def revalidate_selection(
    fresh_seat_map: SeatMap,
    seat_ids: list[str],
    max_total_budget_paisa: int | None = None,
) -> tuple[bool, int, str]:
    """Re-verify selected seats & live price right before checkout preparation."""
    if not fresh_seat_map.online_sales_open:
        return False, 0, "Online ticket sales are closed for this showtime"

    by_id = {s.seat_id.upper(): s for s in fresh_seat_map.seats}
    total_paisa = 0
    unavailable: list[str] = []

    for sid in seat_ids:
        seat = by_id.get(sid.upper())
        if seat is None or seat.status != SeatStatus.AVAILABLE:
            unavailable.append(sid)
            continue
        total_paisa += _effective_price(seat, fresh_seat_map.pricing)

    if unavailable:
        return False, total_paisa, f"Seats no longer available: {', '.join(unavailable)}"

    if max_total_budget_paisa is not None and total_paisa > max_total_budget_paisa:
        return (
            False,
            total_paisa,
            f"Live price changed to {format_bdt(total_paisa)}, exceeding budget {format_bdt(max_total_budget_paisa)}",
        )

    return True, total_paisa, "Seats and price verified available"
