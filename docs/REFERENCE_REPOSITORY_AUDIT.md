# Reference Repository Security & Architecture Audit

**Audit Date:** December 8, 2026  
**Methodology:** Static read-only inspection via GitHub API and raw file retrieval. Neither repository was cloned, installed, or executed.

---

## Summary Comparison

| Criterion | `erfanulfarhan/cineplex-bot` | `ASNaeem/Cineplex_ticket_checker` |
| --- | --- | --- |
| **Status** | Exists (Public, 0 stars, 0 forks, pushed 2026-08-07) | Exists (Public, 0 stars, 0 forks, pushed 2026-08-05) |
| **License** | **None (`license: null`)** — All Rights Reserved | **None (`license: null`)** — All Rights Reserved |
| **Live Compatibility (Dec 2026)** | **BROKEN / OUTDATED** — targets legacy `cineplex-ticket-api.cineplexbd.com/api/v1` & `ticket.cineplexbd.com` | **BROKEN / OUTDATED** — targets legacy `cineplex-ticket-api.cineplexbd.com/api/v1` & `ticket.cineplexbd.com` |
| **Code Reuse Decision** | **DO NOT COPY** (unlicensed, outdated, monolithic) | **DO NOT COPY** (unlicensed, outdated, severe security issues) |

---

## 1. Audit: `https://github.com/erfanulfarhan/cineplex-bot`

### Architecture Overview
- Python monolithic bot (`telegram_bot.py` is 148 KB in a single file) + `aiohttp` local dashboard (`dashboard.py`, 27 KB) + `public_watch.py` (34 KB) + macOS `launchd` watchdog (`watchdog.py`) + offline voice assistant (`voice.py` / `jarvis/jarvis.py` using `faster-whisper`) + Chrome MV3 extension (`extension/`).
- Uses Playwright to save login storage state (`login.json`) and drive checkout up to the payment page (explicitly stops before paying).

### Useful Engineering Ideas (Conceptual Only — Rewritten Cleanly from Scratch)
1. **Shared Schedule Polling (`public_watch.py`):** Explicitly notes that one read of the schedule should serve all active watches rather than multiplying API traffic per watchlist.
2. **Process Heartbeat & Watchdog:** Distinguishes "process alive" from "poller healthy" via periodic heartbeat timestamps.
3. **Fallback Seat Blocks & Excluded Front Rows:** Standing orders support fallback seat preferences and front-row exclusions.
4. **Never Auto-Pay Without Authorization:** Explicitly stops at the payment handoff screen.

### Security, Supply-Chain & Operational Findings
1. **No Open-Source License (Legal Risk):** `license: null` means code cannot legally be copied or redistributed.
2. **Outdated Website Integration:** Hardcodes `https://cineplex-ticket-api.cineplexbd.com/api/v1` and `https://ticket.cineplexbd.com/home`, which now 301-redirect to `starcineplex.com` / `api.kichole.com`.
3. **Unauthenticated Control Panel Risk (`dashboard.py`):** `docker-compose.yml` explicitly warns that the dashboard has **no authentication** and exposes `POST /api/book`; relies solely on binding to `127.0.0.1`.
4. **Main-World `fetch`/`XHR` Hooking (`extension/capture.js`):** Injects into `world: "MAIN"` to monkey-patch `window.fetch` and `XMLHttpRequest` and relay `Authorization` headers via `window.postMessage` (origin-scoped, no external exfiltration observed, but fragile and unnecessary now that `api.kichole.com` read endpoints are public).
5. **Heavy / Unnecessary Dependencies:** Pulls `faster-whisper`, `pillow`, `playwright`, `aiohttp`, `python-telegram-bot`, and optional Gemini/OpenAI/Anthropic API keys in `jarvis.py` — far heavier than required for reliable ticket monitoring.
6. **Platform Lock-in:** Heavily tied to macOS (`launchd` plists, AppleScript iMessage, macOS `say`).
7. **Plaintext Session Files:** Stores full browser `storage_state` (`login.json`) and secrets (`config.py`) unencrypted on disk.
8. **Credential Exfiltration / Telemetry:** No malicious exfiltration or hidden third-party telemetry was found in the inspected files.

---

## 2. Audit: `https://github.com/ASNaeem/Cineplex_ticket_checker`

### Architecture Overview
- Lightweight Python script (`checker.py`, `cineplex_api.py`, `auto_login.py`, `notifier.py`, `server.py`) plus a GitHub Actions workflow (`.github/workflows/checker.yml` running `.github/run_cloud.py`).
- Polls every 30 seconds and sends Windows toast/sound, webhook, or Telegram alerts.

### Useful Engineering Ideas (Conceptual Only)
1. **Title Normalization:** Strips punctuation and spaces for resilient movie title comparison.
2. **Multi-Channel Notifications:** Supports desktop toast + Telegram alerts.

### Security, Compliance & Supply-Chain Findings (CRITICAL)
1. **CRITICAL — Hardcoded Credentials Committed in `.env.example`:**
   - `.env.example` lines 13–14 contain what appear to be real plaintext credentials (`CINEPLEX_EMAIL` phone number and non-placeholder `CINEPLEX_PASSWORD`). Committed secrets in public repos represent severe credential exposure.
2. **CRITICAL — Anti-Bot / CAPTCHA Evasion Attempts (`auto_login.py` & `.github/run_cloud.py`):**
   - Explicitly launches Chromium with `--disable-blink-features=AutomationControlled`, spoofs `navigator.webdriver = undefined`, simulates synthetic mouse movements to inflate reCAPTCHA v3 scores, hardcodes a reCAPTCHA sitekey, and attempts automated Cloudflare clearance bypass. **CineSniper strictly prohibits all anti-bot, CAPTCHA, and WAF evasion techniques.**
3. **HIGH — PowerShell Command Injection Risk (`notifier.py`):**
   - Interpolates notification `title` and `message` directly into a PowerShell command string (`powershell -Command ...`) with only single-quote doubling (`replace("'", "''")`). Untrusted movie titles or payloads containing PowerShell escape sequences/subexpressions could pose injection risks.
4. **HIGH — Token Printing & Plaintext Storage (`.github/run_cloud.py`, `extract_token.js`):**
   - Logs bearer token prefixes to GitHub Actions stdout (`print(f"... {token[:20]}...")`) and stores credentials/tokens in plaintext `.env` / `config.json`.
5. **MEDIUM — Outdated API & Broken Compatibility:**
   - Hardcodes `https://cineplex-ticket-api.cineplexbd.com/api/v1` and `https://ticket.cineplexbd.com/login` (now deprecated/redirected).
6. **MEDIUM — Unpinned Dependencies (`requirements.txt`):**
   - Uses loose `>=` version specifiers (`requests>=2.28.0`, `playwright>=1.40.0`) without hashes or lockfiles.
7. **MEDIUM — Invalid JSON in Health Endpoint (`server.py`):**
   - Returns Python `str(dict)` (single quotes) with `Content-type: application/json` instead of `json.dumps(...)`.
8. **No Open-Source License:** `license: null` — All Rights Reserved.
9. **Credential Exfiltration / Telemetry:** No hidden third-party exfiltration servers were observed; network calls target only Cineplex, Telegram, and user-supplied `WEBHOOK_URL`.

---

## 3. Architectural Lessons Applied to CineSniper

1. **Zero legacy code copied** — CineSniper is built 100% clean-room targeting the real Dec 2026 `starcineplex.com` + `api.kichole.com` platform.
2. **Zero browser/WAF/CAPTCHA evasion** — Public catalogue/showtime/seat APIs are accessed cleanly via async HTTPX; Cloudflare Turnstile & payment authentication are strictly respected (`AWAITING_AUTHORIZATION`).
3. **No hardcoded secrets, ever** — Strict `.env.example` with dummy placeholders only, OS keyring credential storage, automatic secret redaction in logs/API responses.
4. **Single shared poll** — One ~50 ms `GET /inventory/api/shows` serves unlimited simultaneous watchlists across all 9 branches.
5. **Safe subprocess / notification handling** — Zero shell interpolation with untrusted strings.
