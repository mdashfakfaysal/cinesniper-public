# STAR Cineplex Bangladesh — Live System Research

**Investigation Date:** December 8, 2026 (Asia/Dhaka, UTC+6)  
**Target Domains Investigated:** `https://www.starcineplex.com/`, `https://ticket.cineplexbd.com/`, `https://starcineplex.com/`, `https://id.starcineplex.com/`, `https://api.kichole.com/`  
**Method:** Ordinary browser navigation, Chrome DevTools resource inspection, read-only HTTP header/JSON analysis. Zero authentication bypasses, zero CAPTCHA bypasses, zero real-money transactions.

---

## 1. Confirmed Findings vs. Assumptions

### Confirmed Findings (Directly Observed on Dec 8, 2026)

1. **Canonical Domain Migration (Major Platform Overhaul)**
   - `https://www.starcineplex.com/` returns `301 Moved Permanently` → `https://starcineplex.com/`.
   - `https://ticket.cineplexbd.com/` (the legacy booking domain targeted by mid-2026 open-source bots) returns `301 Moved Permanently` → `https://starcineplex.com/`.
   - The legacy API (`https://cineplex-ticket-api.cineplexbd.com/api/v1`) has been superseded by a new Next.js App Router storefront (`starcineplex.com`) backed by **Kichole** (`https://api.kichole.com`).

2. **Publicly Accessible Read-Only JSON Endpoints (`https://api.kichole.com`)**
   All read endpoints below return `HTTP 200 OK` (`Content-Type: application/json; charset=utf-8`) on unauthenticated `GET` requests from ordinary HTTP clients (note: `HEAD` requests return `401 Unauthorized` with `Www-Authenticate: Bearer`, so monitoring MUST use `GET`, never `HEAD`):
   - `GET https://api.kichole.com/catalog/api/venues` — Returns all 9 active branches (~6.7 KB, observed latency ~18 ms).
   - `GET https://api.kichole.com/catalog/api/movies` — Returns full movie catalogue including `isNowShowing` (32 titles) and `isUpcoming` (17 titles, including `Avengers: Doomsday` with `localReleaseDate: "2026-12-18"`) (~111 KB, observed latency ~50 ms).
   - `GET https://api.kichole.com/inventory/api/shows` — Returns **all active showtimes across all 9 branches in a single JSON array** (241 shows across 3 days, ~263 KB, observed latency ~53 ms).
   - `GET https://api.kichole.com/inventory/api/shows/{showId}` — Returns detailed show metadata, pricing per category, cutoff minutes, and `holdDurationMinutes` (~35 ms).
   - `GET https://api.kichole.com/inventory/api/shows/{showId}/availability` — Returns real-time seat map, availability statuses, orientation flags, aisle coordinates, couple seat metadata, and section bands (~41 ms).
   - `GET https://api.kichole.com/ticketing/api/orgs/0ab00001-0000-0000-0000-000000000001/online-schedule-window` — Returns `{"visibilityHorizonDays": 2}` (today + 2 days = 3-day published schedule window).

3. **All 9 Live Branches Confirmed**

   | Short Code | Branch Name | City | Slug | UUID (`venueId`) | Legacy ID |
   | --- | --- | --- | --- | --- | --- |
   | `BSC` | Bashundhara City Shopping Mall, Panthapath | Dhaka | `bashundhara-city` | `8be12859-1385-45b6-89da-46ab8154ea3d` | 1 |
   | `SS` | Shimanto Shambhar, Dhanmondi 2 | Dhaka | `shimanto-shambhar` | `9dfeb55a-5db5-48a1-b54b-312b94be94b6` | 2 |
   | `SKS` | SKS Tower, Mohakhali | Dhaka | `sks-tower` | `b6bfb03a-e6ca-402c-a115-02ecef7ed060` | 3 |
   | `SNY` | Sony Square, Mirpur | Dhaka | `sony-square` | `07ce0273-2b9f-4563-a02c-bb160284cb3b` | 4 |
   | `BMM` | Bangladesh Military Museum, Bijoy Shoroni | Dhaka | `bangladesh-military-museum` | `c4671ef9-2d06-4d4a-b0aa-d7754aad7e4c` | 5 |
   | `BLI` | Bali Arcade, Chattogram | Chittagong | `bali-arcade` | `429925b0-b1a5-42bd-b109-4d189c608797` | 6 |
   | `CPU` | Centrepoint, Uttara | Dhaka | `centrepoint-uttara` | `1ab63a71-af64-444f-85aa-d682bfd2609c` | 8 |
   | `NRG` | Shimanto Tower, Narayanganj | Narayanganj | `shimanto-tower-narayanganj` | `3b3e2a8a-49d2-42a7-b89d-b170ec54e149` | 9 |
   | `FLS` | Finlay Square, Chattogram | Chittagong | `finlay-square-chattogram` | `ec41bb92-83ea-4eeb-939f-67b1c6ab51bd` | 10 |

4. **Pricing & Currency Structure**
   - All API prices are integer **paisa** (1/100 BDT). Example: `40000` paisa = `৳400.00` BDT.
   - Observed seat categories across live shows: `regular`, `premium`, `semi-recliner`, `recliner`, `lounger`, `vip`, `royal`.
   - Observed formats: `2D`, `3D`.
   - Maximum seats selectable per order on the official seat grid: **10 seats** (`"0 of 10 seats selected"`).

5. **Seat Map Geometry & Auditorium Orientation**
   - Each availability payload provides:
     - `seats[]`: `{seatId, row, column, label, category, status ("Available" | "Booked" | "Locked" | ...), lockedUntil, holdReason, holdUntilUtc, onlineLocked, width, wheelchair, onlineHold}`
     - `orientation`: `{reverseRowOrder: bool, reverseColumnOrder: bool}`
     - `aisleLayout`: `{aislesAreAuthoritative: bool, aisleAfterRows: string[], aisleAfterColumns: int[]}`
     - `coupleSeats`: nullable metadata for paired seats
     - `sectionBands`: `[{name, rows[]}]`
   - **Critical Orientation Finding:** On the Finlay Square live show (`ff5717da-eb76-4edf-b8d4-80bc361df973`), the screen (`Cinema screen, audience view`) renders at the TOP of the grid, Row `A` is rendered closest to the screen, and Row `H` is furthest back, while `orientation.reverseRowOrder` is `true` and `sectionBands[0].rows` lists `["H","G","F","E","D","C","B","A"]`. CineSniper's seat engine models screen-to-back row ordering explicitly and respects `aisleLayout` and `orientation` flags rather than assuming rectangular layouts.

6. **Booking Session, Hold Duration, Authentication, and Payment Flow**
   - Official deep link for any show's seat picker: `https://starcineplex.com/shows/{showId}/seats`.
   - Clicking "Proceed to checkout" without an authenticated session redirects to:
     `https://starcineplex.com/login?returnTo=%2Fshows%2F{showId}%2Fseats%3Fresume%3D1`.
   - **Authentication (`starcineplex.com/login` & `id.starcineplex.com`):**
     - Requires Email + Password + **Cloudflare Turnstile** (`challenges.cloudflare.com` — `"Widget containing a Cloudflare security challenge"`).
     - Internal auth endpoints observed in frontend bundles: `/api/auth/sign-in`, `/api/auth/refresh`, `/api/auth/token`, `/api/auth/password/challenge`.
   - **Hold Duration:** Live show payloads specify `holdDurationMinutes: 2` (very short 2-minute seat hold once checkout starts!).
   - **Payment Methods:** Frontend bundles reference **SSLCommerz** and **SSLCommerz BanglaQR** (`/api/payments/methods`, `/api/payments/intent/{id}`, `/api/payments/banglaqr/{id}`, `/api/checkout-terms/{id}`), which in Bangladesh route through interactive hosted checkout (bKash, Nagad, Visa/Mastercard/Amex 3-D Secure OTP, or BanglaQR scan).

7. **Caching, Conditional Requests, and `robots.txt`**
   - `starcineplex.com/robots.txt` uses Cloudflare Managed Content (`User-agent: * Allow: /`, disallowing AI training crawlers, `Content-Signal: search=yes,ai-train=no,use=reference`).
   - `api.kichole.com` responses do **not** currently emit `ETag` or `Last-Modified` headers (`Transfer-Encoding: chunked`). Sending `If-None-Match` still returns `200 OK`.
   - `starcineplex.com` HTML pages return `403 Forbidden` to bare Python `urllib` User-Agents, whereas `api.kichole.com` serves clean JSON over HTTPS with standard HTTPX headers and connection reuse.

---

## 2. Uncertainties & Unverified Areas

- **Authenticated Seat-Hold & Checkout Payload Schemas:** Because we did not log into a user account or initiate a real booking during Phase 0, the exact POST body of `/api/bookings` and `/api/payments/intent/{id}` requires an authenticated user session to observe.
- **Exact Rate-Limit Thresholds:** `api.kichole.com` does not return `X-RateLimit-*` headers on normal single requests. Exact burst limits are unknown; therefore CineSniper enforces conservative, respectful polling defaults (e.g., 60s normal / 15s release-window minimum, single shared catalogue fetch for all watchlists, full `Retry-After` compliance, exponential backoff, and circuit breaker).
- **Cloud Datacenter IP Accessibility:** `starcineplex.com` sits behind Cloudflare. While local residential/office IPs in Bangladesh reach `api.kichole.com` in ~20–55 ms without challenge, cloud VPS IP ranges (AWS/GCP/Azure/GitHub Actions) may experience stricter Cloudflare WAF scrutiny. CineSniper is therefore designed **local-first** (Windows background service) with optional Docker deployment where permitted.

---

## 3. Proposed Integration Strategy

| Capability | Integration Mechanism | Support Status |
| --- | --- | --- |
| Branch, Movie & Upcoming Discovery | Direct async `GET` to `api.kichole.com/catalog/api/{venues,movies}` (shared cache) | **Fully Supported (Live)** |
| Ticket Release & Showtime Detection | Single shared async `GET` to `api.kichole.com/inventory/api/shows` + SHA-256 diffing | **Fully Supported (Live — ~50ms)** |
| Real-Time Seat Map & Pricing | On-demand async `GET` to `api.kichole.com/inventory/api/shows/{id}/availability` (only for matched shows!) | **Fully Supported (Live — ~41ms)** |
| Mode A — Instant Alert | Deep link `https://starcineplex.com/shows/{id}/seats` + seat recommendations + price via Dashboard & Telegram | **Fully Supported (Production)** |
| Mode B — Assisted Booking | Pre-selects optimal showtime & seats, verifies live availability & BDT budget, prepares durable booking record, opens/links official checkout | **Fully Supported (Default Production Mode)** |
| Mode C — Authorized Automatic Purchase | **Provider-Blocked for unattended execution** due to Cloudflare Turnstile login challenge and SSLCommerz/BanglaQR interactive OTP/3DS/QR payment auth. Enforces all guardrails and transitions cleanly to `AWAITING_AUTHORIZATION`. | **Gated / Transitions to `AWAITING_AUTHORIZATION`** |
