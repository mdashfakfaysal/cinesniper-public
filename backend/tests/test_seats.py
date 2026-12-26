"""Extensive unit tests for deterministic geometry-aware seat intelligence."""
from app.models import AisleLayout, Seat, SeatMap, SeatPreferences, SeatStatus, SectionBand
from seats.engine import ordered_rows_screen_to_back, recommend_seats, revalidate_selection


def _make_hall(
    rows: list[str] | None = None,
    cols: int = 10,
    aisle_cols: list[int] | None = None,
    booked: set[str] | None = None,
    locked: set[str] | None = None,
    wheelchair: set[str] | None = None,
    couple: set[str] | None = None,
    reverse_row: bool = False,
) -> SeatMap:
    rows = rows or ["A", "B", "C", "D", "E", "F", "G", "H"]
    booked = booked or set()
    locked = locked or set()
    wheelchair = wheelchair or set()
    couple = couple or set()
    pricing = {"regular": 40000, "premium": 60000, "vip": 90000}
    seats: list[Seat] = []
    for r in rows:
        cat = "regular" if r in {"A", "B", "C"} else ("vip" if r == "H" else "premium")
        for c in range(1, cols + 1):
            sid = f"{r}{c:02d}"
            st = SeatStatus.BOOKED if sid in booked else (SeatStatus.LOCKED if sid in locked else SeatStatus.AVAILABLE)
            seats.append(
                Seat(
                    seat_id=sid,
                    row=r,
                    column=c,
                    label=sid,
                    category=cat,
                    price_paisa=pricing[cat],
                    status=st,
                    wheelchair=sid in wheelchair,
                    couple_seat=sid in couple,
                    width=2 if sid in couple else 1,
                )
            )
    bands = [
        SectionBand(name="VIP", rows=["H"]) if reverse_row else SectionBand(name="Regular", rows=["A", "B", "C"]),
        SectionBand(name="Premium", rows=["G", "F", "E", "D"] if reverse_row else ["D", "E", "F", "G"]),
        SectionBand(name="Regular", rows=["C", "B", "A"]) if reverse_row else SectionBand(name="VIP", rows=["H"]),
    ]
    return SeatMap(
        show_id="test-show",
        total_seats=len(seats),
        available_seats=sum(1 for s in seats if s.status == SeatStatus.AVAILABLE),
        reverse_row_order=reverse_row,
        aisle_layout=AisleLayout(aisles_are_authoritative=True, aisle_after_columns=aisle_cols or []),
        section_bands=bands,
        seats=seats,
        pricing=pricing,
    )


def test_reverse_row_order_maps_screen_to_back_correctly():
    hall = _make_hall(reverse_row=True)
    order = ordered_rows_screen_to_back(hall)
    assert order[0] == "A"
    assert order[-1] == "H"

    # Real-world STAR Cineplex edge case: section_bands omits a middle row (E) while reverse_row_order=True
    hall_missing_band_row = hall.model_copy(
        update={
            "section_bands": [
                SectionBand(name="VIP", rows=["H"]),
                SectionBand(name="Premium", rows=["G", "F", "D"]),
                SectionBand(name="Regular", rows=["C", "B", "A"]),
            ]
        }
    )
    assert ordered_rows_screen_to_back(hall_missing_band_row) == ["A", "B", "C", "D", "E", "F", "G", "H"]


def test_front_row_is_penalized_relative_to_middle_rows():
    hall = _make_hall()
    recs = recommend_seats(hall, SeatPreferences(ticket_count=2, max_total_budget_paisa=150000))
    assert recs
    top = recs[0]
    assert top.row in {"E", "F", "G"}
    assert top.row != "A"
    assert top.is_adjacent is True
    assert any("horizontal center" in r.lower() for r in top.reasons)


def test_aisle_breaks_adjacency():
    # Center aisle right after column 5 -> col 5 and col 6 must NEVER be paired as adjacent!
    hall = _make_hall(cols=10, aisle_cols=[5])
    recs = recommend_seats(hall, SeatPreferences(ticket_count=2, require_adjacent=True), max_results=20)
    assert recs
    for rec in recs:
        cols = sorted(s.column for s in rec.seats)
        assert cols != [5, 6], f"Aisle split violated by {rec.seat_labels}"


def test_prohibited_rows_and_wheelchair_strictly_enforced():
    hall = _make_hall(wheelchair={"F05", "F06"})
    prefs = SeatPreferences(
        ticket_count=2,
        prohibited_rows=["A", "B", "C", "G", "H"],
        allow_wheelchair=False,
    )
    recs = recommend_seats(hall, prefs, max_results=10)
    assert recs
    for rec in recs:
        assert rec.row not in {"A", "B", "C", "G", "H"}
        assert all(not s.wheelchair for s in rec.seats)


def test_budget_hard_constraint_never_violated():
    hall = _make_hall()  # regular=400 BDT, premium=600 BDT, vip=900 BDT
    # Budget 900 BDT for 2 seats -> only regular (800 BDT) fits; premium (1200 BDT) must be excluded!
    recs = recommend_seats(hall, SeatPreferences(ticket_count=2, max_total_budget_paisa=90000))
    assert recs
    assert all(r.total_price_paisa <= 90000 for r in recs)
    assert all(r.category == "regular" for r in recs)

    # Budget too low for any 2 seats -> empty result (never silently ignore budget!)
    assert recommend_seats(hall, SeatPreferences(ticket_count=2, max_total_budget_paisa=50000)) == []


def test_revalidate_detects_sold_seats_and_price_hike():
    hall = _make_hall(booked={"F05"})
    ok, _, msg = revalidate_selection(hall, ["F05", "F06"], max_total_budget_paisa=150000)
    assert ok is False and "F05" in msg

    hall_open = _make_hall()
    ok2, total, msg2 = revalidate_selection(hall_open, ["F05", "F06"], max_total_budget_paisa=100000)
    assert ok2 is False and total == 120000 and "exceeding budget" in msg2.lower()

    ok3, total3, _ = revalidate_selection(hall_open, ["F05", "F06"], max_total_budget_paisa=150000)
    assert ok3 is True and total3 == 120000
