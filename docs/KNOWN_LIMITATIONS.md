# Known Limitations & Provider Constraints

## 1. Mode C (Unattended Automatic Purchase) — Provider-Blocked
- **Reason:** Live inspection on December 8, 2026 confirmed that STAR Cineplex (`starcineplex.com/login` / `id.starcineplex.com`) enforces **Cloudflare Turnstile** on account sign-in, and checkout routes through hosted **SSLCommerz / BanglaQR** requiring interactive user payment authentication (bKash/Nagad PIN/OTP, card 3-D Secure OTP, or BanglaQR scan).
- **CineSniper Behavior:** In strict compliance with security and provider rules, CineSniper never bypasses Turnstile, CAPTCHA, or payment authentication. Mode B (`assisted_booking`) is the default production mode, and Mode C cleanly enforces all guardrails and transitions to `AWAITING_AUTHORIZATION` with pre-ranked seats and the official checkout link.

## 2. 2-Minute Provider Seat Hold Window
- Live show metadata specifies `holdDurationMinutes: 2`. When alerted via Dashboard or Telegram, users should open the official checkout link promptly once tickets drop.

## 3. Local-First Power & Sleep Constraint
- When running locally on a Windows PC, background monitoring **cannot continue while the computer is powered off or asleep**. For uninterrupted 24/7 monitoring, run the provided Docker deployment (`docker-compose.yml`) on an always-on machine (note: cloud datacenter IPs may face stricter Cloudflare WAF filtering than residential Bangladesh IPs).

## 4. Conditional HTTP Headers Not Emitted by Provider
- `api.kichole.com` does not currently send `ETag` or `Last-Modified` headers. CineSniper mitigates downstream load using a single shared `/inventory/api/shows` fetch (~263 KB) and SHA-256 content-hash diffing.

## 5. Desktop Notification Style
- To eliminate shell/PowerShell injection risks observed in reference repos, Windows desktop alerts currently use safe native `winsound.MessageBeep` audio cues alongside in-app and Telegram notifications. Native WinRT toast notifications can be added in the packaging phase by Codex without invoking shell strings.
