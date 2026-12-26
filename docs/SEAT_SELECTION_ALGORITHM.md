# Geometry-Aware Seat Selection Algorithm

Implemented in [`backend/seats/engine.py`](../backend/seats/engine.py).

## 1. Real Auditorium Geometry Modeling

STAR Cineplex auditoriums are **not** simple rectangles (for example, live Bashundhara City VIP Hall verified on Dec 8, 2026 has 12-seat front rows `A–C`, 14-seat middle rows `D–G` with a right-side aisle block `D1–D2`, a center projection gap in Row `H`, and `reverseColumnOrder=True`).

CineSniper models each auditorium deterministically:
1. **Screen-to-Back Row Ordering (`ordered_rows_screen_to_back`):** Uses `section_bands` and `reverse_row_order` to map Row index `0` closest to the screen and index `N-1` furthest back, inserting any rows omitted by `section_bands` into their natural alphabetic position.
2. **Authoritative Aisle & Gap Adjacency:** Two seats are adjacent **if and only if** they share a row, have consecutive column indices (`|c1 - c2| == 1`), AND the lower column is **not** in `aisle_layout.aisle_after_columns`. Missing seats or sold/locked seats split rows into disjoint contiguous runs.

## 2. Hard Constraints (Never Silently Violated)
- `online_sales_open == True`
- `seat.status == AVAILABLE` (booked, locked, held, and unavailable seats are excluded)
- `row not in prohibited_rows`
- `not seat.wheelchair` unless `allow_wheelchair=True`
- `require_adjacent=True` strictly eliminates split groups
- `sum(seat.price_paisa) <= max_total_budget_paisa` (exact integer paisa arithmetic)
- When `allow_alternatives=False`, `preferred_categories`, `preferred_rows`, and `preferred_seats` are enforced strictly.

## 3. Scoring Formula (0–100)

Configurable `SeatWeights` (defaults):
- **Horizontal Center (`0.30`):** \( 1 - (|c_{\text{group}} - c_{\text{hall}}| / \text{half\_span})^{1.2} \) relative to the full screen axis.
- **Vertical Viewing Distance (`0.30`):** Non-linear curve peaking at `ideal_depth_ratio` (default `0.62`, roughly 60% back from screen). Front row (`row_idx == 0`) in halls with \(\ge 4\) rows is explicitly capped at `0.15` so front-row centered seats never outrank middle rows.
- **Adjacency (`0.15`):** `1.0` for unbroken adjacent blocks, `0.25` for permitted split fallbacks.
- **User Preference (`0.15`):** Rewards exact preferred seats (`1.0`), preferred rows (`0.95`), preferred categories (`0.90`), and couple seats (`+0.20` when `prefer_couple_seats=True`).
- **Category & Budget Value (`0.10`):** Weighted tier quality (`regular: 0.55` to `royal: 1.00`) combined with budget headroom.

Deterministic tie-breaking: `(-score, total_price_paisa, seat_labels)`. Every recommendation returns human-readable `reasons[]` and per-component `score_breakdown`.
