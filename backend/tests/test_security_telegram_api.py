"""Tests for security boundaries, secret redaction, Telegram access control, and FastAPI endpoints."""
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import Database
from app.main import create_app
from notifications.telegram_bot import TelegramControlBot
from security import rate_limit
from security.network import OutboundPolicyError, assert_allowed_outbound_url
from security.redaction import redact_mapping, redact_text


def test_secret_redaction_strips_tokens_passwords_cards():
    sample = (
        # Build a synthetic example so no token literal appears in source.
        f"Telegram {123456789}:{'x' * 35} "
        "Authorization: Bearer supersecretjwtvalue12345 "
        "password=MyPassword99 card 4111-1111-1111-1111"
    )
    redacted = redact_text(sample)
    assert "[REDACTED_TELEGRAM_TOKEN]" in redacted and "x" * 35 not in redacted
    assert "supersecretjwtvalue" not in redacted
    assert "MyPassword99" not in redacted
    assert "4111-1111" not in redacted

    mapped = redact_mapping({"token": "abc", "nested": {"cvv": "999", "movie": "Dune"}})
    assert mapped["token"] == "[REDACTED]"
    assert mapped["nested"]["cvv"] == "[REDACTED]"
    assert mapped["nested"]["movie"] == "Dune"


def test_outbound_network_allowlist_blocks_ssrf():
    assert assert_allowed_outbound_url("https://api.kichole.com/inventory/api/shows").startswith("https://")
    assert assert_allowed_outbound_url("https://api.telegram.org/bot123/getMe").startswith("https://")
    with pytest.raises(OutboundPolicyError):
        assert_allowed_outbound_url("http://api.kichole.com/inventory/api/shows")
    with pytest.raises(OutboundPolicyError):
        assert_allowed_outbound_url("https://evil.example.com/exfiltrate")
    with pytest.raises(OutboundPolicyError):
        assert_allowed_outbound_url("https://169.254.169.254/latest/meta-data")


async def test_telegram_allowlist_commands_and_single_use_tokens(tmp_path: Path):
    db = Database(tmp_path / "tg.db")
    stopped = {"emergency": False, "cancelled": None}
    bot = TelegramControlBot(
        bot_token="offline-test-placeholder",
        allowed_user_ids={42001},
        db=db,
        get_runtime_snapshot=lambda: {
            "running": True,
            "provider": {"display_name": "SIM", "provider_id": "dry_run", "supports_unattended_auto_purchase": False},
            "emergency_stop": stopped["emergency"],
            "total_polls": 3,
            "catalogue_counts": {"shows": 2, "movies": 3},
            "circuit_breaker": {"state": "closed", "consecutive_failures": 0},
            "movies_preview": [{"title": "Avengers: Doomsday", "is_now_showing": True, "local_release_date": "2026-12-18"}],
        },
        on_start_monitor=lambda: None,
        on_stop_monitor=lambda: None,
        on_emergency_stop=lambda _a: stopped.__setitem__("emergency", True),
        on_cancel_booking=lambda bid, _a: stopped.__setitem__("cancelled", bid),
    )

    # Unauthorized user MUST be rejected
    denied = await bot.handle_command(99999, "/status")
    assert "Access denied" in denied

    # Authorized user commands work
    assert "CineSniper" in await bot.handle_command(42001, "/help")
    assert "RUNNING" in await bot.handle_command(42001, "/status")
    assert "Avengers: Doomsday" in await bot.handle_command(42001, "/movies")
    created_msg = await bot.handle_command(42001, "/watch Avengers: Doomsday | Finlay Square | 2 | 1500")
    assert "Watchlist created" in created_msg
    assert "Avengers: Doomsday" in await bot.handle_command(42001, "/watchlist")

    # Single-use action token works once, fails on replay
    tok = bot.issue_action_token("cancel_booking", "bk-12345678", 42001)
    r1 = await bot.handle_callback(42001, f"cancel:{tok}")
    assert "bk-12345" in r1 and stopped["cancelled"] == "bk-12345678"
    r2 = await bot.handle_callback(42001, f"cancel:{tok}")
    assert "expired or already used" in r2

    # Emergency stop command
    stop_msg = await bot.handle_command(42001, "/stopall")
    assert "EMERGENCY STOP" in stop_msg and stopped["emergency"] is True
    await bot.stop()
    db.close()


@pytest.fixture
def api_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setattr("app.main.get_secret", lambda _name: "")
    return Settings(
        _env_file=None,
        provider="dry_run",
        db_path=str(tmp_path / "api.db"),
        log_dir=str(tmp_path / "logs"),
        auto_start_monitor=False,
        desktop_notifications=False,
        api_token="local-secret-token",
        telegram_bot_token="",
        telegram_allowed_user_ids="",
    )


@pytest.fixture
def api_client(api_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings=api_settings)) as client:
        yield client


def test_api_requires_bearer_token(api_client: TestClient, subtests):
    # Both requests fail before dispatch, so the matrix can share one isolated app.
    for method, path in [
        ("GET", "/api/venues"),
        ("GET", "/api/movies"),
        ("GET", "/api/shows"),
        ("GET", "/api/shows/sample/seats"),
        ("POST", "/api/seats/evaluate"),
        ("GET", "/api/watchlists"),
        ("GET", "/api/bookings"),
        ("GET", "/api/analytics"),
        ("GET", "/api/settings"),
        ("POST", "/api/monitor/poll"),
        ("POST", "/api/watchlists"),
    ]:
        with subtests.test(method=method, path=path):
            missing = api_client.request(method, path)
            assert missing.status_code == 401
            assert missing.headers["WWW-Authenticate"] == "Bearer"
            invalid = api_client.request(method, path, headers={"Authorization": "Bearer invalid"})
            assert invalid.status_code == 403


def test_api_token_guard_under_reverse_proxy_prefix(api_settings: Settings):
    with TestClient(create_app(settings=api_settings), root_path="/prefix") as client:
        assert client.get("/prefix/api/settings").status_code == 401
        assert client.get("/prefix/api/health").json() == {"status": "ok"}
        assert client.get("/prefix/api/settings", headers={"Authorization": "Bearer local-secret-token"}).status_code == 200


def test_health_redacts_runtime_information_without_valid_bearer(api_client: TestClient):
    for headers in ({}, {"Authorization": "Bearer invalid"}):
        response = api_client.get("/api/health", headers=headers)
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert response.headers["Cache-Control"] == "no-store"

    response = api_client.get("/api/health", headers={"Authorization": "Bearer local-secret-token"})
    assert response.status_code == 200
    assert response.json()["timezone"] == "Asia/Dhaka"
    assert response.json()["monitor"]["total_polls"] == 0
    assert response.headers["Cache-Control"] == "no-store"


def test_api_allows_local_use_without_configured_token(api_settings: Settings):
    api_settings.api_token = ""
    with TestClient(create_app(settings=api_settings)) as client:
        assert client.get("/api/watchlists").status_code == 200
        assert client.get("/api/health").json()["timezone"] == "Asia/Dhaka"


def test_cors_preflight_uses_existing_localhost_allowlist(api_client: TestClient):
    headers = {
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "Authorization",
    }
    local = api_client.options("/api/settings", headers=headers)
    assert local.status_code == 200
    assert local.headers["Access-Control-Allow-Origin"] == headers["Origin"]
    remote = api_client.options("/api/settings", headers={**headers, "Origin": "https://example.com"})
    assert remote.status_code == 400
    assert "Access-Control-Allow-Origin" not in remote.headers


def test_seat_routes_share_rate_limit_without_charging_unauthorized_calls(
    api_settings: Settings, monkeypatch: pytest.MonkeyPatch,
):
    now = 100.0
    monkeypatch.setattr(rate_limit, "monotonic", lambda: now)
    seat_path = "/api/shows/sample/seats"
    evaluate_path = "/api/seats/evaluate"
    payload = {"show_id": "sample"}
    with TestClient(create_app(settings=api_settings)) as client:
        assert client.get(seat_path).status_code == 401
        client.headers["Authorization"] = "Bearer local-secret-token"
        for _ in range(3):
            assert client.get(seat_path).status_code == 200
            assert client.post(evaluate_path, json=payload).status_code == 200

        get_limited = client.get(seat_path)
        post_limited = client.post(evaluate_path, json=payload)
        for response in (get_limited, post_limited):
            assert response.status_code == 429
            assert response.headers["Retry-After"] == "2"

        now += 2
        assert client.post(evaluate_path, json=payload).status_code == 200
        assert client.get(seat_path).status_code == 429


def test_manual_poll_rate_limit_skips_monitor_work_until_refill(api_settings: Settings, monkeypatch: pytest.MonkeyPatch):
    now = 100.0
    monkeypatch.setattr(rate_limit, "monotonic", lambda: now)
    with TestClient(create_app(settings=api_settings)) as client:
        client.headers["Authorization"] = "Bearer local-secret-token"
        assert client.post("/api/monitor/poll").status_code == 200

        limited = client.post("/api/monitor/poll")
        assert limited.status_code == 429
        assert limited.headers["Retry-After"] == "15"
        assert client.get("/api/health").json()["monitor"]["total_polls"] == 1

        now += 15
        assert client.post("/api/monitor/poll").status_code == 200
        assert client.get("/api/health").json()["monitor"]["total_polls"] == 2


@pytest.mark.usefixtures("sample_show_clock")
def test_fastapi_full_workflow(api_client: TestClient):
    api_client.headers["Authorization"] = "Bearer local-secret-token"
    created = api_client.post(
        "/api/watchlists",
        json={
            "movie_title": "Avengers: Doomsday",
            "preferred_branches": ["Finlay Square"],
            "ticket_count": 2,
            "max_total_budget_bdt": 1500,
            "booking_mode": "assisted_booking",
        },
    )
    assert created.status_code == 201
    watchlist_id = created.json()["id"]

    poll = api_client.post("/api/monitor/poll")
    assert poll.status_code == 200
    assert poll.json()["bookings_triggered"] == 1

    shows = api_client.get("/api/shows").json()
    assert len(shows) >= 1
    seats = api_client.get(f"/api/shows/{shows[0]['id']}/seats?ticket_count=2&max_budget_bdt=1500")
    assert seats.status_code == 200
    assert len(seats.json()["recommendations"]) >= 1

    injected = api_client.post("/api/dry-run/inject-release", json={})
    assert injected.status_code == 200 and injected.json()["is_simulated"] is True
    assert api_client.delete(f"/api/watchlists/{watchlist_id}").status_code == 200
