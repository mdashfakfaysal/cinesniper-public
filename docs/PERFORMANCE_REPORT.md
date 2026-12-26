# CineSniper Performance & Benchmark Report

**Measurement Date:** December 8, 2026  
**Testing Environment:** Windows 11 (`win32 10.0.26300`), Python 3.12.10, Node.js 26.14.0, Residential Bangladesh ISP (Asia/Dhaka), Live STAR Cineplex API (`https://api.kichole.com`).  
**Benchmark Script:** [`scripts/benchmark.py`](../scripts/benchmark.py) (reproducible anytime; zero fabricated metrics).

---

## 1. Live Provider Latency (Measured Against Real STAR Cineplex API)

| Operation | Payload Scope | Measured Latency |
| --- | --- | --- |
| `GET /catalog/api/venues` (cold TLS) | All 9 active branches | **273.64 ms** |
| `GET /catalog/api/movies` (keep-alive) | Full 49-movie catalogue | **39.75 ms** |
| `GET /inventory/api/shows` (3 samples) | All **241 showtimes** across all 9 branches | **58.04 ms median** (116.35 / 58.04 / 39.55 ms) |
| `GET /inventory/api/shows/{id}/availability` | Live **248-seat** auditorium map | **58.89 ms** |

### Comparison vs. Naive Browser-Heavy Monitoring
- A conventional Playwright/Selenium monitor loading `starcineplex.com/showtimes` and iterating across 9 branches + rendering Next.js assets typically takes **60–180 seconds** per full sweep and consumes **350–600 MB RAM** per browser process.
- CineSniper's single shared async `GET /inventory/api/shows` sweeps all 9 branches in **58.04 ms median** (**>1,000x faster** than naive browser-per-branch sweeps) with **zero browser processes** running!

---

## 2. Internal Critical Path Latency (Measured, 100 Iterations)

Critical path measured: **Movie Title Match → Showtime Match → 80-Seat Geometry Evaluation & Top-5 Ranking** (isolated from network I/O):

| Metric | Measured Result | Target | Status |
| --- | --- | --- | --- |
| Min | **1.001 ms** | <100 ms | PASS |
| Median | **1.754 ms** | <100 ms | **PASS (57x faster than target)** |
| P95 | **3.186 ms** | <100 ms | PASS |
| Max | **31.351 ms** | <100 ms | PASS |
| Full Booking Orchestrator + SQLite WAL Write | **4.59 ms** | <100 ms | PASS |
| Live FastAPI Poll Cycle Internal Processing | **1.46–4.20 ms** | <100 ms | PASS |

---

## 3. Resource Footprint & Build Size (Measured)

| Resource | Measured Value | Target | Status |
| --- | --- | --- | --- |
| Idle Process RSS (benchmark startup) | **41.38 MB** | <100 MB | PASS |
| Active Live FastAPI + Monitor RSS | **55.27–68.20 MB** | <100 MB | PASS |
| Idle CPU Usage (`psutil` sample) | **0.0%** | Near-zero | PASS |
| Permanently Running Browser Processes | **0** | 0 | PASS |
| Frontend Production Build (`frontend/dist`) | **280.1 KB raw / 84.4 KB gzipped** (`index.js` 82.06 KB gz, `index.css` 2.20 KB gz) | Minimal | PASS |

---

## 4. Limitations & Future Optimization Opportunities
- `api.kichole.com` currently omits `ETag` and `Last-Modified` headers; CineSniper already forwards `If-None-Match` if enabled in the future and uses local SHA-256 content hashing so unchanged polls skip all DB writes and seat fetches.
- On the first cold request, TLS handshake adds ~200 ms; HTTP keep-alive eliminates this overhead on subsequent polls (~40–58 ms).
