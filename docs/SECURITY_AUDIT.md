# CineSniper Security & Code Poisoning Audit

**Audit Date:** December 8, 2026  
**Scope:** Complete CineSniper backend (`backend/`), frontend (`frontend/`), scripts (`scripts/`), Docker configuration, and all runtime/dev dependencies.

---

## 1. Dependency Supply-Chain Audit

### Backend (`backend/requirements.txt`) — 7 Runtime Dependencies (Pinned Exact Versions)
`fastapi==0.115.12`, `uvicorn[standard]==0.34.0`, `httpx==0.28.1`, `pydantic==2.11.3`, `pydantic-settings==2.8.1`, `keyring==25.6.0`, `tzdata==2025.2` (plus test-only: `pytest==8.3.5`, `pytest-asyncio==0.26.0`, `psutil==7.0.0`).
- **Zero** unnecessary frameworks (no Celery, Redis, Playwright daemon, Whisper/ML models, or paid AI SDKs).
- **Zero** custom post-install scripts or untrusted third-party wheels.

### Frontend (`frontend/package.json`) — 3 Runtime Dependencies
`react`, `react-dom`, `lucide-react` (+ `typescript`, `vite`, `@types/react`, `@types/react-dom`).
- `npm install` audit result: **0 vulnerabilities across 71 audited packages**.

---

## 2. Vulnerability & Threat Checklist

| Category | Status | Evidence / Control |
| --- | --- | --- |
| **Hardcoded Secrets / Credentials** | **PASS** | Verified zero real tokens, passwords, or keys across entire repository. `.env` gitignored; `.env.example` contains blank/safe defaults only. |
| **Credential Exfiltration / Hidden Telemetry** | **PASS** | `backend/security/network.py` enforces HTTPS-only allowlist (`starcineplex.com`, `www.starcineplex.com`, `id.starcineplex.com`, `api.kichole.com`, `api.telegram.org`). Verified by `test_outbound_network_allowlist_blocks_ssrf`. |
| **Secret Redaction in Logs** | **PASS** | `backend/security/redaction.py` redacts Telegram bot tokens, Bearer tokens, JWTs, passwords, PINs, OTPs, and 13–19 digit card numbers. Verified by `test_secret_redaction_strips_tokens_passwords_cards`. |
| **SQL Injection** | **PASS** | All SQLite queries in `backend/app/database.py` use parameterized `?` bindings; `update_watchlist` maps only Pydantic-validated field keys to static column names. |
| **Command Injection** | **PASS** | Zero `os.system`, `subprocess` shell strings, or PowerShell string interpolation (desktop audio uses native `winsound.MessageBeep`). |
| **XSS / CSRF** | **PASS** | React auto-escapes all rendered strings; zero `dangerouslySetInnerHTML`. CORS restricted to local origins with `allow_credentials=False`. Optional Bearer token (`CINESNIPER_API_TOKEN`) checked with `secrets.compare_digest`. |
| **SSRF** | **PASS** | All outbound URLs pass through `assert_allowed_outbound_url()`. Blocks `http://`, arbitrary domains, and cloud metadata IPs (`169.254.169.254`). |
| **Race Conditions / Double Booking** | **PASS** | Per-watchlist `asyncio.Lock`, SQLite `UNIQUE(idempotency_key)`, and atomic one-booking-per-watchlist check. Verified by `test_mode_a_and_b_and_idempotency`. |
| **Telegram Authorization Bypass** | **PASS** | Strict numeric `allowed_user_ids` gate + SHA-256 hashed single-use expiring callback tokens (`action_tokens`). Verified by `test_telegram_allowlist_commands_and_single_use_tokens`. |
| **Insecure Credential Storage** | **PASS** | Telegram bot token stored via Windows Credential Manager (`keyring`), never returned in `GET /api/settings` or logged. |
| **CAPTCHA / Payment Auth Bypass** | **PASS** | Zero evasion code. Cloudflare Turnstile and SSLCommerz/BanglaQR payment flows strictly hand off to the user (`AWAITING_AUTHORIZATION`). |

---

## 3. Outstanding Risks & Recommendations
1. **Localhost Unauthenticated Default:** When `CINESNIPER_API_TOKEN` is blank, any local process on the machine can reach `http://127.0.0.1:8420/api/*`. Setting `CINESNIPER_API_TOKEN` in `.env` enables Bearer auth on all mutating endpoints.
2. **Database File Permissions:** Ensure `data/cinesniper.db` resides in a user-private directory (default under repo `data/`) on shared Windows machines.
3. **Browser Checkout Handoff:** Users complete login and payment directly on `https://starcineplex.com` — always verify the browser address bar shows `https://starcineplex.com` before entering credentials or authorizing bKash/Nagad/card OTPs.
