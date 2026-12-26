import React, { useEffect, useMemo, useRef, useState } from "react";
import { Armchair, CalendarDays, ChevronDown, Crosshair, ExternalLink, MapPin, RefreshCw, RotateCcw, Sliders, Sparkles, X } from "lucide-react";
import type { Movie, Seat, SeatMap, SeatPreferences, SeatRecommendation, SeatWeights, Showtime, Venue } from "../types";
import { api, formatPaisa } from "../api/client";
import { SeatMapCanvas, categoryColor, computeRowOrder } from "../components/SeatMapCanvas";
import { Poster, SimTag, Stepper, Switch, errorText } from "../components/ui";
import { navigate, seatsPath } from "../router";
import { formatShortDate, relativeDayLabel } from "../lib/format";

interface Props {
  shows: Showtime[];
  movies: Movie[];
  venues: Venue[];
  initialShowId: string | null;
}

/** Backend defaults from app/models.py SeatWeights / SeatPreferences. */
const DEFAULT_WEIGHTS: SeatWeights = {
  horizontal_center: 0.3,
  vertical_distance: 0.3,
  adjacency: 0.15,
  user_preference: 0.15,
  category_value: 0.1,
};
const DEFAULT_DEPTH = 0.62;

const WEIGHT_META: Array<{ key: keyof SeatWeights; label: string; short: string; color: string; hint: string }> = [
  { key: "horizontal_center", label: "Centre of screen", short: "Centre", color: "#f3c063", hint: "Favour seats near the horizontal middle" },
  { key: "vertical_distance", label: "Viewing depth", short: "Depth", color: "#ff9f6e", hint: "Distance from the ideal row depth" },
  { key: "adjacency", label: "Sitting together", short: "Together", color: "#7cc8ff", hint: "No aisle split inside the group" },
  { key: "user_preference", label: "Your row & seat picks", short: "Prefs", color: "#3ddc97", hint: "Preferred rows / seats below" },
  { key: "category_value", label: "Tier value", short: "Value", color: "#c9a6ff", hint: "Comfort per taka" },
];

const sameWeights = (a: SeatWeights, b: SeatWeights) => WEIGHT_META.every(({ key }) => Math.abs(a[key] - b[key]) < 1e-9);

export const SeatIntelligencePage: React.FC<Props> = ({ shows, movies, venues, initialShowId }) => {
  const pickDefaultShow = (list: Showtime[]) => (list.find((s) => s.time >= "17:00" && s.available_seats >= 2) ?? list[0])?.id || "";

  const [showId, setShowId] = useState<string>(initialShowId || pickDefaultShow(shows));
  const [ticketCount, setTicketCount] = useState(2);
  const [maxBudget, setMaxBudget] = useState(2000);
  const [requireAdjacent, setRequireAdjacent] = useState(true);
  const [category, setCategory] = useState("");
  const [weights, setWeights] = useState<SeatWeights>(DEFAULT_WEIGHTS);
  const [depth, setDepth] = useState(DEFAULT_DEPTH);
  const [allowWheelchair, setAllowWheelchair] = useState(false);
  const [preferredRows, setPreferredRows] = useState<string[]>([]);
  const [prohibitedRows, setProhibitedRows] = useState<string[]>([]);
  const [preferredSeats, setPreferredSeats] = useState<string[]>([]);
  const [tunerOpen, setTunerOpen] = useState(false);

  const [selectedRank, setSelectedRank] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [seatMap, setSeatMap] = useState<SeatMap | null>(null);
  const [recs, setRecs] = useState<SeatRecommendation[]>([]);
  const [checkoutUrl, setCheckoutUrl] = useState("");
  const [inspected, setInspected] = useState<Seat | null>(null);
  const [usedEvaluate, setUsedEvaluate] = useState(false);
  const reqSeq = useRef(0);

  const moviesById = useMemo(() => new Map(movies.map((m) => [m.id, m])), [movies]);
  const venuesById = useMemo(() => new Map(venues.map((v) => [v.id, v])), [venues]);

  useEffect(() => {
    if (initialShowId) {
      setShowId(initialShowId);
    } else if (!showId && shows.length > 0) {
      // Prefer an evening/future showtime that is still open for online booking
      const future = shows.find((s) => s.time >= "17:00" && s.available_seats >= 2);
      setShowId((future ?? shows[0]).id);
    }
  }, [initialShowId, shows]);

  // Keep the URL shareable: /seats/:showId
  useEffect(() => {
    if (showId && initialShowId !== showId) navigate(seatsPath(showId), { replace: true });
  }, [showId]);

  // Seat labels are per-hall; drop seat-level picks when the screening changes.
  useEffect(() => {
    setInspected(null);
    setPreferredSeats([]);
  }, [showId]);

  const isTuned =
    !sameWeights(weights, DEFAULT_WEIGHTS) ||
    Math.abs(depth - DEFAULT_DEPTH) > 1e-9 ||
    allowWheelchair ||
    preferredRows.length > 0 ||
    prohibitedRows.length > 0 ||
    preferredSeats.length > 0;

  const loadSeats = async () => {
    if (!showId) return;
    const seq = ++reqSeq.current;
    setLoading(true);
    setError("");
    try {
      let res;
      if (isTuned) {
        // Custom weights / rows / seats → POST /api/seats/evaluate (integer paisa budget)
        const prefs: SeatPreferences = {
          ticket_count: ticketCount,
          max_total_budget_paisa: maxBudget >= 100 ? Math.round(maxBudget) * 100 : null,
          preferred_categories: category ? [category] : [],
          preferred_rows: preferredRows,
          prohibited_rows: prohibitedRows,
          preferred_seats: preferredSeats,
          require_adjacent: requireAdjacent,
          allow_alternatives: true,
          allow_wheelchair: allowWheelchair,
          prefer_couple_seats: false,
          ideal_depth_ratio: depth,
          weights,
        };
        res = await api.evaluateSeats(showId, prefs);
      } else {
        res = await api.getShowSeats(showId, {
          ticket_count: ticketCount,
          max_budget_bdt: maxBudget,
          require_adjacent: requireAdjacent,
          category: category || undefined,
        });
      }
      if (seq !== reqSeq.current) return;
      setSeatMap(res.seat_map);
      setRecs(res.recommendations);
      setCheckoutUrl(res.checkout_url);
      setSelectedRank(1);
      setUsedEvaluate(isTuned);
    } catch (e) {
      if (seq === reqSeq.current) setError(errorText(e));
    } finally {
      if (seq === reqSeq.current) setLoading(false);
    }
  };

  // Show switch loads immediately; preference tweaks are debounced.
  const lastShow = useRef<string>("");
  useEffect(() => {
    if (!showId) return;
    const immediate = lastShow.current !== showId;
    lastShow.current = showId;
    const t = window.setTimeout(() => void loadSeats(), immediate ? 0 : 280);
    return () => window.clearTimeout(t);
  }, [showId, ticketCount, maxBudget, requireAdjacent, category, weights, depth, allowWheelchair, preferredRows, prohibitedRows, preferredSeats]);

  const show = shows.find((s) => s.id === showId);
  const movie = show ? moviesById.get(show.movie_id) : undefined;
  const venue = show ? venuesById.get(show.venue_id) : undefined;

  const groupedShows = useMemo(() => {
    const groups = new Map<string, Showtime[]>();
    for (const s of shows) groups.set(s.movie_id, [...(groups.get(s.movie_id) ?? []), s]);
    return [...groups.entries()]
      .map(([mid, list]) => ({ title: moviesById.get(mid)?.title ?? mid, list: list.sort((a, b) => (a.date + a.time + a.venue_id).localeCompare(b.date + b.time + b.venue_id)) }))
      .sort((a, b) => a.title.localeCompare(b.title));
  }, [shows, moviesById]);

  const categories = seatMap ? Object.keys(seatMap.pricing).length ? Object.keys(seatMap.pricing) : Array.from(new Set(seatMap.seats.map((s) => s.category))) : [];
  const weightSum = WEIGHT_META.reduce((acc, { key }) => acc + weights[key], 0) || 1;
  const rowOrder = useMemo(() => (seatMap ? computeRowOrder(seatMap) : []), [seatMap]);

  const toggleIn = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const preferRow = (row: string) => {
    setPreferredRows((l) => toggleIn(l, row));
    setProhibitedRows((l) => l.filter((x) => x !== row));
  };
  const avoidRow = (row: string) => {
    setProhibitedRows((l) => toggleIn(l, row));
    setPreferredRows((l) => l.filter((x) => x !== row));
  };
  const resetTuning = () => {
    setWeights(DEFAULT_WEIGHTS);
    setDepth(DEFAULT_DEPTH);
    setAllowWheelchair(false);
    setPreferredRows([]);
    setProhibitedRows([]);
    setPreferredSeats([]);
  };

  const inspectedRank = inspected ? recs.find((r) => r.seat_labels.includes(inspected.label))?.rank : undefined;

  return (
    <div>
      <div className="cs-header">
        <div>
          <div className="cs-eyebrow">Seat intelligence</div>
          <h1 className="cs-page-title">
            Find the <em>perfect seats</em>
          </h1>
          <p className="cs-page-sub">Geometry-aware ranking across viewing angle, depth, aisles and your BDT budget — on the live auditorium map.</p>
        </div>
        <div className="cs-row-actions">
          <button className="cs-btn" onClick={() => void loadSeats()} disabled={loading || !showId}>
            <RefreshCw size={14} className={loading ? "cs-spin" : ""} /> {loading ? "Refreshing…" : "Refresh live map"}
          </button>
          {checkoutUrl && (
            <a className="cs-btn cs-btn-primary" href={checkoutUrl} target="_blank" rel="noreferrer">
              <ExternalLink size={14} /> Official STAR Cineplex checkout
            </a>
          )}
        </div>
      </div>

      <div className="cs-ticket">
        <Poster movie={movie} title={movie?.title ?? "—"} eager />
        <div style={{ minWidth: 0 }}>
          <div className="cs-ticket-title">
            {movie?.title ?? (shows.length ? "Choose a screening" : "Loading screenings…")} {show?.is_simulated && <SimTag />}
          </div>
          {show && (
            <div className="cs-ticket-meta">
              <span>
                <MapPin size={12} /> {venue?.name ?? show.venue_id}
              </span>
              <span>
                <CalendarDays size={12} /> {relativeDayLabel(show.date)} · {formatShortDate(show.date)} · <strong className="cs-num">{show.time}</strong>
              </span>
              <span className="cs-badge cs-badge-gold">{show.format}</span>
              <span>
                <Armchair size={12} /> {seatMap?.available_seats ?? show.available_seats}/{seatMap?.total_seats ?? show.total_seats} free
              </span>
              {show.min_price_paisa > 0 && (
                <span className="cs-num">
                  {formatPaisa(show.min_price_paisa)}
                  {show.max_price_paisa > show.min_price_paisa ? ` – ${formatPaisa(show.max_price_paisa)}` : ""}
                </span>
              )}
            </div>
          )}
        </div>
        <div className="cs-field">
          <label htmlFor="cs-show-select">Screening</label>
          <select id="cs-show-select" className="cs-select" value={showId} onChange={(e) => setShowId(e.target.value)}>
            {!show && showId && <option value={showId}>Show {showId.slice(0, 8)}…</option>}
            {groupedShows.map((g) => (
              <optgroup key={g.title} label={g.title}>
                {g.list.map((s) => (
                  <option key={s.id} value={s.id}>
                    {venuesById.get(s.venue_id)?.short_code ?? ""} · {s.date} {s.time} ({s.format}) · {s.available_seats} free
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </div>
      </div>

      {error && (
        <div className="cs-banner cs-banner-danger" role="alert">
          <span>{error}</span>
        </div>
      )}

      <div className="cs-seat-layout">
        <div className="cs-card" style={{ padding: 0, overflow: "hidden" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, padding: "16px 20px 12px" }}>
            <h2 className="cs-card-title" style={{ margin: 0 }}>
              <span>
                <Crosshair size={15} color="var(--cs-accent-gold)" /> Auditorium
              </span>
            </h2>
            <div className="cs-row-actions">
              {usedEvaluate && <span className="cs-badge cs-badge-gold">Custom weights</span>}
              {seatMap && (
                <span className="cs-badge cs-badge-info cs-num">
                  {seatMap.available_seats}/{seatMap.total_seats} available
                </span>
              )}
            </div>
          </div>
          <div style={{ padding: "0 12px 12px" }}>
            {seatMap ? (
              <SeatMapCanvas
                seatMap={seatMap}
                recommendations={recs}
                selectedRank={selectedRank}
                onSelectRank={setSelectedRank}
                inspectedLabel={inspected?.label ?? null}
                onInspect={setInspected}
                preferredRows={preferredRows}
                prohibitedRows={prohibitedRows}
                preferredSeats={preferredSeats}
              />
            ) : (
              <div className="cs-skeleton" style={{ height: 420, borderRadius: 18 }} aria-busy="true" aria-label="Loading seat map" />
            )}
          </div>
          {inspected && seatMap && (
            <div className="cs-inspector" aria-live="polite">
              <div className="cs-inspector-seat" style={{ borderTop: `3px solid ${categoryColor(inspected.category)}` }}>
                {inspected.label}
              </div>
              <div className="cs-inspector-facts">
                <span>
                  Tier <b>{inspected.category.replace(/-/g, " ")}</b>
                </span>
                <span>
                  Price <b className="cs-num">{formatPaisa(inspected.price_paisa)}</b>
                </span>
                <span>
                  Row <b>{inspected.row.toUpperCase()}</b> · {rowOrder.indexOf(inspected.row.toUpperCase()) + 1} of {rowOrder.length} from screen
                </span>
                <span>
                  Status <b>{inspected.status === "booked" || inspected.status === "unavailable" ? "sold" : inspected.status === "locked" ? "held" : "available"}</b>
                </span>
                {inspectedRank && (
                  <span style={{ color: "var(--cs-accent-gold)" }}>
                    In pick <b style={{ color: "inherit" }}>#{inspectedRank}</b>
                  </span>
                )}
              </div>
              <div className="cs-row-actions" style={{ marginLeft: "auto" }}>
                <button className="cs-chip" aria-pressed={preferredRows.includes(inspected.row.toUpperCase())} onClick={() => preferRow(inspected.row.toUpperCase())}>
                  Prefer row {inspected.row.toUpperCase()}
                </button>
                <button className="cs-chip" aria-pressed={prohibitedRows.includes(inspected.row.toUpperCase())} onClick={() => avoidRow(inspected.row.toUpperCase())}>
                  Avoid row {inspected.row.toUpperCase()}
                </button>
                {inspected.status === "available" && (
                  <button className="cs-chip" aria-pressed={preferredSeats.includes(inspected.label.toUpperCase())} onClick={() => setPreferredSeats((l) => toggleIn(l, inspected.label.toUpperCase()))}>
                    Anchor on {inspected.label}
                  </button>
                )}
                <button className="cs-btn cs-btn-ghost cs-btn-icon cs-btn-sm" onClick={() => setInspected(null)} aria-label="Close seat inspector">
                  <X size={14} />
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="cs-stack" style={{ gap: "var(--cs-space-4)" }}>
          <div className="cs-card">
            <h2 className="cs-card-title">
              <span>
                <Sliders size={15} color="var(--cs-accent-gold)" /> Constraints
              </span>
            </h2>
            <div className="cs-control-row">
              <div className="cs-field">
                <span className="cs-field-label">Tickets</span>
                <Stepper value={ticketCount} min={1} max={10} onChange={setTicketCount} label="tickets" />
              </div>
              <div className="cs-field">
                <label htmlFor="cs-budget">Max total (৳)</label>
                <input id="cs-budget" className="cs-input cs-num" type="number" min={100} step={100} value={maxBudget} onChange={(e) => setMaxBudget(Number(e.target.value))} />
              </div>
            </div>
            <div className="cs-control-row" style={{ marginTop: 14, gridTemplateColumns: "minmax(0,1fr) auto", alignItems: "center" }}>
              <select className="cs-select" aria-label="Seat tier" value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">Any tier</option>
                {categories.map((c) => (
                  <option key={c} value={c}>
                    {c.replace(/-/g, " ")} {seatMap?.pricing[c] ? `· ${formatPaisa(seatMap.pricing[c])}` : ""}
                  </option>
                ))}
              </select>
              <Switch checked={requireAdjacent} onChange={setRequireAdjacent} label="Together" />
            </div>

            <div className="cs-tuner">
              <button className="cs-tuner-toggle" aria-expanded={tunerOpen} aria-controls="cs-tuner-panel" onClick={() => setTunerOpen((v) => !v)}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Sparkles size={14} color="var(--cs-accent-gold)" /> Tune the engine
                  {isTuned && <span className="cs-badge cs-badge-gold">Custom</span>}
                </span>
                <ChevronDown size={16} className="chev" />
              </button>
              <div className="cs-weight-bar" aria-hidden="true">
                {WEIGHT_META.map(({ key, color }) => (
                  <i key={key} style={{ flexGrow: weights[key] || 0.0001, background: color }} />
                ))}
              </div>
              {tunerOpen && (
                <div id="cs-tuner-panel">
                  {WEIGHT_META.map(({ key, label, color, hint }) => {
                    const share = Math.round((weights[key] / weightSum) * 100);
                    return (
                      <div className="cs-weight" key={key}>
                        <label htmlFor={`w-${key}`} title={hint}>
                          <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, background: color, marginRight: 8 }} />
                          {label}
                        </label>
                        <output htmlFor={`w-${key}`}>{share}%</output>
                        <input
                          id={`w-${key}`}
                          className="cs-range"
                          type="range"
                          min={0}
                          max={1}
                          step={0.05}
                          value={weights[key]}
                          style={{ ["--pct" as string]: `${weights[key] * 100}%` }}
                          onChange={(e) => setWeights({ ...weights, [key]: Number(e.target.value) })}
                        />
                      </div>
                    );
                  })}

                  <div className="cs-weight" style={{ marginTop: 18 }}>
                    <label htmlFor="w-depth">Ideal depth · front ↔ back</label>
                    <output htmlFor="w-depth">{Math.round(depth * 100)}%</output>
                    <input
                      id="w-depth"
                      className="cs-range"
                      type="range"
                      min={0.1}
                      max={0.95}
                      step={0.01}
                      value={depth}
                      style={{ ["--pct" as string]: `${((depth - 0.1) / 0.85) * 100}%` }}
                      onChange={(e) => setDepth(Number(e.target.value))}
                    />
                  </div>
                  <div style={{ marginTop: 16 }}>
                    <Switch checked={allowWheelchair} onChange={setAllowWheelchair} label="Include wheelchair spaces" />
                  </div>

                  {(preferredRows.length > 0 || prohibitedRows.length > 0 || preferredSeats.length > 0) && (
                    <div className="cs-chips" style={{ marginTop: 14 }}>
                      {preferredRows.map((r) => (
                        <span key={`p${r}`} className="cs-badge cs-badge-ok">
                          Prefer {r}
                          <button className="cs-chip-x" aria-label={`Remove preferred row ${r}`} onClick={() => setPreferredRows((l) => l.filter((x) => x !== r))}>
                            <X size={9} />
                          </button>
                        </span>
                      ))}
                      {prohibitedRows.map((r) => (
                        <span key={`a${r}`} className="cs-badge cs-badge-danger">
                          Avoid {r}
                          <button className="cs-chip-x" aria-label={`Remove avoided row ${r}`} onClick={() => setProhibitedRows((l) => l.filter((x) => x !== r))}>
                            <X size={9} />
                          </button>
                        </span>
                      ))}
                      {preferredSeats.map((s) => (
                        <span key={`s${s}`} className="cs-badge cs-badge-gold">
                          Seat {s}
                          <button className="cs-chip-x" aria-label={`Remove anchored seat ${s}`} onClick={() => setPreferredSeats((l) => l.filter((x) => x !== s))}>
                            <X size={9} />
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                  <p className="cs-muted" style={{ fontSize: 11.5, margin: "12px 0 0" }}>
                    Tip: click any seat on the map to prefer or avoid its row, or anchor the group on it.
                  </p>
                  <button className="cs-btn cs-btn-sm cs-btn-ghost" style={{ marginTop: 10 }} onClick={resetTuning} disabled={!isTuned}>
                    <RotateCcw size={12} /> Reset to engine defaults
                  </button>
                </div>
              )}
            </div>
          </div>

          <div className="cs-card">
            <h2 className="cs-card-title">
              <span>Top seat groups</span>
              <span className="cs-badge">{recs.length}</span>
            </h2>
            {recs.length ? (
              <div className="cs-stack">
                {recs.map((r) => (
                  <button key={r.rank} className="cs-rec" aria-pressed={selectedRank === r.rank} onClick={() => setSelectedRank(r.rank)}>
                    <div className="cs-rec-head">
                      <span className="cs-rec-rank">{r.rank}</span>
                      <span style={{ minWidth: 0 }}>
                        <span className="cs-rec-seats" style={{ display: "block" }}>
                          {r.seat_labels.join(" · ")}
                        </span>
                        <span className="cs-rec-sub">
                          Row {r.row} · {r.category.replace(/-/g, " ")}
                          {r.is_adjacent ? " · together" : " · split"}
                        </span>
                      </span>
                      <span className="cs-rec-score">
                        <strong className="cs-num">{Math.round(r.score)}</strong>
                        <span className="cs-num">{r.total_price_display}</span>
                      </span>
                    </div>
                    <div className="cs-breakdown" aria-label="Score breakdown">
                      {WEIGHT_META.map(({ key, short, color }) => {
                        const v = r.score_breakdown[key];
                        if (v === undefined) return null;
                        return (
                          <span className="cs-breakdown-item" key={key} title={`${short}: ${Math.round(v)}/100`}>
                            {short}
                            <span className="cs-breakdown-track">
                              <i style={{ width: `${Math.max(0, Math.min(100, v))}%`, background: color }} />
                            </span>
                          </span>
                        );
                      })}
                    </div>
                    {selectedRank === r.rank && r.reasons.length > 0 && (
                      <ul className="cs-reasons">
                        {r.reasons.map((reason, i) => (
                          <li key={i}>{reason}</li>
                        ))}
                      </ul>
                    )}
                  </button>
                ))}
              </div>
            ) : (
              <div className="cs-empty" style={{ padding: "20px 8px" }}>
                <Armchair size={22} />
                <div>
                  {seatMap && !seatMap.online_sales_open
                    ? "Online sales are closed for this screening (past cutoff). Choose an upcoming showtime above."
                    : loading
                      ? "Ranking seats…"
                      : "No seat groups satisfy the selected budget and adjacency constraints."}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
