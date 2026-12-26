# CineSniper Automated Test Report

**Execution Date:** December 8, 2026  
**Command:** `cd backend && .\.venv\Scripts\pytest.exe -v`  
**Result:** **29 passed, 0 failed (100% pass rate)** in **3.37 seconds**.  
**Frontend Type-Check & Build:** `cd frontend && npm run build` — **0 TypeScript errors**, clean Vite production build in **3.59 seconds**.

---

## Test Suite Breakdown

| Test File | Tests | Coverage Scope |
| --- | --- | --- |
| `tests/test_currency_tz.py` | 7 | BDT ↔ paisa integer conversions, formatted string parsing (`৳1,500`, `Tk 450.50`), negative/foreign rejection, `Asia/Dhaka` booking cutoffs |
| `tests/test_matcher.py` | 3 | Title normalization (punctuation, case, roman numerals, `&`), exact/alias/uncertain confidence gating, showtime filtering (branches, opening day, preferred vs alternative time windows, formats) |
| `tests/test_seats.py` | 6 | `reverse_row_order` & missing `section_bands` row handling (real Bashundhara Hall case), front-row penalty vs middle rows, authoritative aisle splitting, prohibited rows & wheelchair exclusion, strict BDT budget enforcement, pre-checkout revalidation (sold seats & price hikes) |
| `tests/test_provider_and_irregular_seats.py` | 2 | `StarCineplexProvider` HTTP mock parsing, HTTP 429 `Retry-After` extraction, schema drift detection, HTTP 401 auth expiry, irregular row lengths, missing seat gaps, couple-seat scoring |
| `tests/test_booking_sm.py` | 3 | Mode A (`instant_alert`) & Mode B (`assisted_booking`), concurrent race-condition idempotency, 1-booking-per-watchlist guardrail, uncertain-match auto-purchase downgrade, emergency stop, simulated confirmation block, uncertain payment reconciliation, illegal transition rejection |
| `tests/test_monitoring_resilience.py` | 4 | Circuit breaker `CLOSED -> OPEN -> HALF_OPEN -> CLOSED` + `Retry-After`, SHA-256 change detection & notification deduplication, SQLite state persistence across process restart, schema drift / auth expiry / transient outage safe recovery, OS `SingleInstanceLock` duplicate daemon prevention |
| `tests/test_security_telegram_api.py` | 4 | Secret redaction (Telegram tokens, Bearer, passwords, cards), SSRF / outbound host allowlist, Telegram user-ID allowlist + all core commands + single-use callback token replay prevention, full FastAPI E2E workflow + Bearer auth guard + Dry-Run release injection |

## Live Verification Performed (Read-Only, Zero Purchases)
- Live FastAPI server verified against `https://api.kichole.com` returning 9 venues, 49 movies (including upcoming *Avengers: Doomsday* on `2026-12-18`), 241 showtimes, and real multi-section auditorium seat maps (72-seat Finlay Square & 113-seat/248-seat Bashundhara City halls).
- Visual browser E2E verification completed on `http://127.0.0.1:8420`.

