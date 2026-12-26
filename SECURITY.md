# Security Policy — CineSniper

CineSniper is treated as financially sensitive local-first software.

## Security Guarantees
1. **Zero Unauthorized Purchases:** Default booking mode is `assisted_booking`. Global `CINESNIPER_ALLOW_LIVE_PURCHASES` defaults to `false`. Simulated bookings cannot be confirmed as live transactions.
2. **Zero Credential Collection for Payments:** CineSniper never collects, stores, transmits, or logs payment card numbers, CVVs, mobile banking PINs, or OTPs. All payment completion occurs exclusively on STAR Cineplex's official hosted checkout (`starcineplex.com` / SSLCommerz / BanglaQR).
3. **OS Credential Storage:** Sensitive secrets such as the optional Telegram bot token are stored in Windows Credential Manager via `keyring` (with environment variable fallback), never written to plaintext project files.
4. **Automatic Secret Redaction:** `backend/security/redaction.py` scrubs Telegram bot tokens, Bearer tokens, JWTs, passwords, PINs, OTPs, and card PANs from all structured logs before hitting disk or stdout.
5. **Strict Outbound Network Allowlist:** `backend/security/network.py` enforces HTTPS-only outbound connections restricted strictly to:
   - `starcineplex.com`, `www.starcineplex.com`, `id.starcineplex.com`
   - `api.kichole.com`
   - `api.telegram.org`
6. **Telegram Access Control:** Commands and inline callbacks from any Telegram user ID outside `CINESNIPER_TELEGRAM_ALLOWED_USER_IDS` are immediately rejected and written to `audit_logs`. Sensitive callback actions require short-lived, single-use SHA-256 hashed tokens.
7. **Loopback Binding & Optional API Token:** FastAPI binds to `127.0.0.1:8420` by default. Set `CINESNIPER_API_TOKEN` to require `Authorization: Bearer <token>` on all state-mutating endpoints.

## Reporting Vulnerabilities
Inspect [`docs/SECURITY_AUDIT.md`](docs/SECURITY_AUDIT.md) for the current audit posture and open an issue without including real credentials or live booking tokens.
