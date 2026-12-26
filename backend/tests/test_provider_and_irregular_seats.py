"""Additional provider adapter & irregular auditorium geometry tests."""
import httpx
import pytest

from app.config import Settings
from app.models import AisleLayout, Seat, SeatMap, SeatPreferences, SeatStatus
from providers.base import ProviderAuthExpiredError, ProviderSchemaDriftError, ProviderTransientError
from providers.star_cineplex import StarCineplexProvider
from seats.engine import recommend_seats


async def test_star_cineplex_adapter_parses_live_schema_and_detects_drift():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/catalog/api/venues":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "v1",
                        "shortCode": "FLS",
                        "slug": "finlay-square-chattogram",
                        "name": {"en": "Finlay Square, Chattogram", "bn": "ফিনলে স্কয়ার"},
                        "cityName": "Chittagong",
                        "address": {"en": "Level 7, Finlay Square"},
                        "isActive": True,
                        "cineplexbdLocationId": 10,
                    }
                ],
            )
        if request.url.path == "/inventory/api/shows":
            return httpx.Response(429, headers={"Retry-After": "45"})
        if request.url.path == "/catalog/api/movies":
            return httpx.Response(200, json={"unexpected": "object_instead_of_list"})
        return httpx.Response(401)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = StarCineplexProvider(Settings(), client=client)

    venues = await provider.fetch_venues()
    assert len(venues) == 1 and venues[0].short_code == "FLS"

    with pytest.raises(ProviderTransientError) as exc_429:
        await provider.fetch_shows()
    assert exc_429.value.retry_after_seconds == 45.0

    with pytest.raises(ProviderSchemaDriftError):
        await provider.fetch_movies()

    with pytest.raises(ProviderAuthExpiredError):
        await provider.fetch_seat_map("show-1")

    await client.aclose()


def test_irregular_row_lengths_missing_seats_and_couple_preference():
    seats = [
        # Row E has missing center seat E05 (gap -> E04 & E06 are NOT adjacent)
        Seat(seat_id="E03", row="E", column=3, label="E03", category="premium", price_paisa=50000, status=SeatStatus.AVAILABLE),
        Seat(seat_id="E04", row="E", column=4, label="E04", category="premium", price_paisa=50000, status=SeatStatus.AVAILABLE),
        Seat(seat_id="E06", row="E", column=6, label="E06", category="premium", price_paisa=50000, status=SeatStatus.AVAILABLE),
        Seat(seat_id="E07", row="E", column=7, label="E07", category="premium", price_paisa=50000, status=SeatStatus.AVAILABLE),
        # Row F has couple seats at F05, F06
        Seat(seat_id="F05", row="F", column=5, label="F05", category="vip", price_paisa=70000, status=SeatStatus.AVAILABLE, couple_seat=True, width=2),
        Seat(seat_id="F06", row="F", column=6, label="F06", category="vip", price_paisa=70000, status=SeatStatus.AVAILABLE, couple_seat=True, width=2),
    ]
    smap = SeatMap(
        show_id="irreg-1",
        total_seats=len(seats),
        available_seats=len(seats),
        aisle_layout=AisleLayout(),
        seats=seats,
        pricing={"premium": 50000, "vip": 70000},
    )
    recs = recommend_seats(
        smap,
        SeatPreferences(ticket_count=2, require_adjacent=True, prefer_couple_seats=True, max_total_budget_paisa=160000),
    )
    assert recs
    assert recs[0].seat_labels == ["F05", "F06"]
    # Ensure E04 and E06 were never paired across the missing E05 gap
    assert all(r.seat_labels != ["E04", "E06"] for r in recs)
