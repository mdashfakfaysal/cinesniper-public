import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Maximize2, Minus, Plus } from "lucide-react";
import type { Seat, SeatMap, SeatRecommendation } from "../types";
import { formatPaisa } from "../api/client";
import { SimTag } from "./ui";

interface Props {
  seatMap: SeatMap;
  recommendations: SeatRecommendation[];
  selectedRank: number;
  onSelectRank?: (rank: number) => void;
  inspectedLabel?: string | null;
  onInspect?: (seat: Seat | null) => void;
  preferredRows?: string[];
  prohibitedRows?: string[];
  preferredSeats?: string[];
}

/* ──────────────────────────────────────────────────────────────────────────
   Layout geometry — screen-to-back ordering matching backend seats/engine.py.
   This block is intentionally kept identical in behaviour to the original
   implementation: section_bands order → reverse_row_order → missing rows
   spliced alphabetically; reverse_column_order; aisle_after_columns/rows.
   ────────────────────────────────────────────────────────────────────────── */
export function computeRowOrder(seatMap: SeatMap): string[] {
  const presentRows = Array.from(new Set(seatMap.seats.map((s) => s.row.toUpperCase())));
  let rowOrder: string[] = [];
  if (seatMap.section_bands.length > 0) {
    for (const band of seatMap.section_bands) {
      for (const r of band.rows) {
        const ru = r.toUpperCase();
        if (presentRows.includes(ru) && !rowOrder.includes(ru)) rowOrder.push(ru);
      }
    }
    if (seatMap.reverse_row_order) rowOrder.reverse();
    const missing = presentRows.filter((r) => !rowOrder.includes(r)).sort();
    for (const m of missing) {
      const idx = rowOrder.findIndex((ex) => m < ex);
      if (idx === -1) rowOrder.push(m);
      else rowOrder.splice(idx, 0, m);
    }
  } else {
    rowOrder = presentRows.sort();
  }
  return rowOrder;
}

export function computeColumns(seatMap: SeatMap): number[] {
  const allCols = seatMap.seats.map((s) => s.column);
  const minCol = Math.min(...allCols, 1);
  const maxCol = Math.max(...allCols, 1);
  const colList = Array.from({ length: maxCol - minCol + 1 }, (_, i) => minCol + i);
  if (seatMap.reverse_column_order) colList.reverse();
  return colList;
}

interface Tier {
  key: string;
  name: string;
  category: string;
  minPrice: number;
}

const CAT_VARS: Record<string, string> = {
  regular: "var(--cs-cat-regular)",
  premium: "var(--cs-cat-premium)",
  "semi-recliner": "var(--cs-cat-semi-recliner)",
  recliner: "var(--cs-cat-recliner)",
  vip: "var(--cs-cat-vip)",
  royal: "var(--cs-cat-royal)",
};
export const categoryColor = (cat: string) => CAT_VARS[cat.toLowerCase()] ?? "var(--cs-cat-regular)";

const ZOOM_MIN = 0.45;
const ZOOM_MAX = 2;

export const SeatMapCanvas: React.FC<Props> = ({
  seatMap,
  recommendations,
  selectedRank,
  onSelectRank,
  inspectedLabel,
  onInspect,
  preferredRows = [],
  prohibitedRows = [],
  preferredSeats = [],
}) => {
  /* ── Recommendation membership ───────────────────────────────────────── */
  const recPrimary = new Set(recommendations[selectedRank - 1]?.seat_labels ?? []);
  const recAlts = new Set(recommendations.filter((r) => r.rank !== selectedRank).flatMap((r) => r.seat_labels));
  const rankOfSeat = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of recommendations) for (const l of r.seat_labels) if (!m.has(l)) m.set(l, r.rank);
    return m;
  }, [recommendations]);

  /* ── Geometry ────────────────────────────────────────────────────────── */
  const layout = useMemo(() => {
    const rowOrder = computeRowOrder(seatMap);
    const colList = computeColumns(seatMap);
    const aisleCols = new Set(seatMap.aisle_layout.aisle_after_columns);
    const aisleRows = new Set(seatMap.aisle_layout.aisle_after_rows.map((r) => r.toUpperCase()));
    const byRowCol = new Map<string, Seat>();
    for (const s of seatMap.seats) byRowCol.set(`${s.row.toUpperCase()}:${s.column}`, s);

    // Tiers: from section_bands when the provider gives them, otherwise from
    // each row's dominant seat category. Band identity is by index, because a
    // hall can contain two separate bands with the same name.
    const seatsByRow = new Map<string, Seat[]>();
    for (const s of seatMap.seats) {
      const r = s.row.toUpperCase();
      seatsByRow.set(r, [...(seatsByRow.get(r) ?? []), s]);
    }
    const dominantCat = (row: string) => {
      const counts = new Map<string, number>();
      for (const s of seatsByRow.get(row) ?? []) counts.set(s.category, (counts.get(s.category) ?? 0) + 1);
      return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "regular";
    };
    const tierOfRow = new Map<string, Tier>();
    if (seatMap.section_bands.length > 0) {
      seatMap.section_bands.forEach((band, i) => {
        const rows = band.rows.map((r) => r.toUpperCase());
        const bandSeats = rows.flatMap((r) => seatsByRow.get(r) ?? []);
        if (!bandSeats.length) return;
        const prices = bandSeats.map((s) => s.price_paisa).filter((p) => p > 0);
        const tier: Tier = {
          key: `band-${i}`,
          name: band.name,
          category: dominantCat(rows.find((r) => seatsByRow.has(r)) ?? rows[0]),
          minPrice: prices.length ? Math.min(...prices) : 0,
        };
        for (const r of rows) if (!tierOfRow.has(r)) tierOfRow.set(r, tier);
      });
    } else {
      for (const r of rowOrder) {
        const cat = dominantCat(r);
        const prices = (seatsByRow.get(r) ?? []).map((s) => s.price_paisa).filter((p) => p > 0);
        tierOfRow.set(r, { key: `cat-${cat}`, name: cat.replace(/-/g, " "), category: cat, minPrice: prices.length ? Math.min(...prices) : 0 });
      }
    }
    const categories = Array.from(new Set(seatMap.seats.map((s) => s.category.toLowerCase())));
    return { rowOrder, colList, aisleCols, aisleRows, byRowCol, tierOfRow, categories };
  }, [seatMap]);

  const { rowOrder, colList, aisleCols, aisleRows, byRowCol, tierOfRow, categories } = layout;
  const prefRowSet = new Set(preferredRows.map((r) => r.toUpperCase()));
  const avoidRowSet = new Set(prohibitedRows.map((r) => r.toUpperCase()));
  const prefSeatSet = new Set(preferredSeats.map((s) => s.toUpperCase()));

  // Gentle row curvature: seats at the edges rise slightly, like a real hall.
  const mid = (colList.length - 1) / 2 || 1;
  const curveFor = (idx: number) => -Math.round(Math.pow((idx - mid) / mid, 2) * 7);

  /* ── Zoom & pan ──────────────────────────────────────────────────────── */
  const viewportRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const [natural, setNatural] = useState({ w: 0, h: 0 });
  const [zoom, setZoom] = useState(1);
  const autoFitDone = useRef<string>("");
  const drag = useRef<{ x: number; y: number; sl: number; st: number; moved: boolean } | null>(null);
  const [dragging, setDragging] = useState(false);

  useLayoutEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const measure = () => setNatural({ w: el.offsetWidth, h: el.offsetHeight });
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const fitZoom = useCallback(() => {
    const vp = viewportRef.current;
    if (!vp || !natural.w) return 1;
    const minFit = vp.clientWidth < 600 ? 0.62 : ZOOM_MIN;
    return Math.max(minFit, Math.min(1.25, (vp.clientWidth - 8) / natural.w));
  }, [natural.w]);

  const centerScroll = useCallback(() => {
    const vp = viewportRef.current;
    if (vp) vp.scrollLeft = (vp.scrollWidth - vp.clientWidth) / 2;
  }, []);

  // Auto-fit once per show (not on every recommendation refresh).
  useEffect(() => {
    if (!natural.w || autoFitDone.current === seatMap.show_id) return;
    autoFitDone.current = seatMap.show_id;
    setZoom(fitZoom());
    requestAnimationFrame(centerScroll);
  }, [natural.w, seatMap.show_id, fitZoom, centerScroll]);

  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;

  /** Zoom around an anchor point (viewport coords) so the content under it stays put. */
  const applyZoom = useCallback((next: number, anchor?: { x: number; y: number }) => {
    const vp = viewportRef.current;
    const prev = zoomRef.current;
    const z = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(next * 100) / 100));
    if (z === prev) return;
    setZoom(z);
    if (vp) {
      const ax = anchor?.x ?? vp.clientWidth / 2;
      const ay = anchor?.y ?? vp.clientHeight / 2;
      const cx = (vp.scrollLeft + ax) / prev;
      const cy = (vp.scrollTop + ay) / prev;
      requestAnimationFrame(() => {
        vp.scrollLeft = cx * z - ax;
        vp.scrollTop = cy * z - ay;
      });
    }
  }, []);

  useEffect(() => {
    const vp = viewportRef.current;
    if (!vp) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const rect = vp.getBoundingClientRect();
      applyZoom(zoomRef.current * (e.deltaY < 0 ? 1.1 : 1 / 1.1), { x: e.clientX - rect.left, y: e.clientY - rect.top });
    };
    vp.addEventListener("wheel", onWheel, { passive: false });
    return () => vp.removeEventListener("wheel", onWheel);
  }, [applyZoom]);

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.pointerType !== "mouse" || e.button !== 0 || !viewportRef.current) return;
    drag.current = { x: e.clientX, y: e.clientY, sl: viewportRef.current.scrollLeft, st: viewportRef.current.scrollTop, moved: false };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current;
    const vp = viewportRef.current;
    if (!d || !vp) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) > 5) {
      d.moved = true;
      setDragging(true);
      setHover(null);
    }
    if (d.moved) {
      vp.scrollLeft = d.sl - dx;
      vp.scrollTop = d.st - dy;
    }
  };
  const endDrag = () => {
    window.setTimeout(() => {
      drag.current = null;
    }, 0);
    setDragging(false);
  };

  /* ── Hover tooltip (fixed so it never clips inside the scroller) ─────── */
  const [hover, setHover] = useState<{ seat: Seat; x: number; y: number } | null>(null);
  const showTip = (seat: Seat, el: HTMLElement) => {
    if (drag.current?.moved) return;
    const r = el.getBoundingClientRect();
    setHover({ seat, x: r.left + r.width / 2, y: r.top });
  };
  useEffect(() => {
    if (!hover) return;
    const clear = () => setHover(null);
    window.addEventListener("scroll", clear, true);
    return () => window.removeEventListener("scroll", clear, true);
  }, [hover]);

  const clickSeat = (seat: Seat) => {
    if (drag.current?.moved) return;
    const rank = rankOfSeat.get(seat.label);
    if (rank && onSelectRank) onSelectRank(rank);
    onInspect?.(inspectedLabel === seat.label ? null : seat);
  };

  const rowPosition = (row: string) => rowOrder.indexOf(row) + 1;
  const statusText = (s: Seat) => (s.status === "unavailable" ? "sold" : s.status === "booked" ? "sold" : s.status === "locked" ? "held" : "available");

  /* ── Render ──────────────────────────────────────────────────────────── */
  let prevTierKey: string | null = null;
  const sizedW = natural.w * zoom;
  const sizedH = natural.h * zoom;

  return (
    <div className="cs-auditorium">
      {seatMap.is_simulated && (
        <div className="cs-map-sim">
          <SimTag />
        </div>
      )}
      <div className="cs-map-toolbar" role="toolbar" aria-label="Seat map zoom">
        <button className="cs-btn cs-btn-ghost cs-btn-icon cs-btn-sm" onClick={() => applyZoom(zoom / 1.2)} aria-label="Zoom out" disabled={zoom <= ZOOM_MIN}>
          <Minus size={14} />
        </button>
        <output aria-live="polite">{Math.round(zoom * 100)}%</output>
        <button className="cs-btn cs-btn-ghost cs-btn-icon cs-btn-sm" onClick={() => applyZoom(zoom * 1.2)} aria-label="Zoom in" disabled={zoom >= ZOOM_MAX}>
          <Plus size={14} />
        </button>
        <button
          className="cs-btn cs-btn-ghost cs-btn-icon cs-btn-sm"
          onClick={() => {
            setZoom(fitZoom());
            requestAnimationFrame(centerScroll);
          }}
          aria-label="Fit to view"
          title="Fit to view"
        >
          <Maximize2 size={13} />
        </button>
      </div>

      <div
        ref={viewportRef}
        className={`cs-map-viewport ${dragging ? "dragging" : ""}`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerLeave={endDrag}
      >
        <div style={{ width: sizedW || "100%", height: sizedH || "auto", margin: "0 auto", position: "relative" }}>
          <div
            ref={stageRef}
            className="cs-map-stage"
            style={{ position: "absolute", top: 0, left: 0, transform: `scale(${zoom})`, transformOrigin: "0 0", minWidth: natural.w ? undefined : "100%" }}
          >
            {/* Curved, glowing screen with a soft projection cone */}
            <div className="cs-screen" aria-hidden="true">
              <svg viewBox="0 0 600 70" preserveAspectRatio="none" style={{ height: 70 }}>
                <defs>
                  <linearGradient id="cs-screen-stroke" x1="0" x2="1">
                    <stop offset="0" stopColor="var(--cs-screen-glow)" stopOpacity="0.1" />
                    <stop offset="0.5" stopColor="var(--cs-screen-glow)" stopOpacity="1" />
                    <stop offset="1" stopColor="var(--cs-screen-glow)" stopOpacity="0.1" />
                  </linearGradient>
                  <radialGradient id="cs-screen-cone" cx="0.5" cy="0" r="0.75" fx="0.5" fy="0">
                    <stop offset="0" stopColor="var(--cs-screen-glow)" stopOpacity="0.16" />
                    <stop offset="0.55" stopColor="var(--cs-screen-glow)" stopOpacity="0.04" />
                    <stop offset="1" stopColor="var(--cs-screen-glow)" stopOpacity="0" />
                  </radialGradient>
                  <filter id="cs-screen-blur" x="-10%" y="-200%" width="120%" height="500%">
                    <feGaussianBlur stdDeviation="5" />
                  </filter>
                </defs>
                <path d="M40 14 Q300 -6 560 14 L600 70 L0 70 Z" fill="url(#cs-screen-cone)" />
                <path d="M40 14 Q300 -6 560 14" fill="none" stroke="url(#cs-screen-stroke)" strokeWidth="8" filter="url(#cs-screen-blur)" />
                <path d="M40 14 Q300 -6 560 14" fill="none" stroke="url(#cs-screen-stroke)" strokeWidth="2.5" strokeLinecap="round" />
              </svg>
              <div className="cs-screen-label">Screen</div>
            </div>

            <div className="cs-seat-grid" role="grid" aria-label="Interactive auditorium seat map, screen at top">
              {rowOrder.map((row) => {
                const tier = tierOfRow.get(row);
                const showTier = tier && tier.key !== prevTierKey;
                if (tier) prevTierKey = tier.key;
                return (
                  <React.Fragment key={row}>
                    {showTier && (
                      <div className="cs-tier" style={{ ["--cat" as string]: categoryColor(tier.category) }} role="presentation">
                        <i />
                        {tier.name}
                        {tier.minPrice > 0 && <b>{formatPaisa(tier.minPrice)}</b>}
                      </div>
                    )}
                    <div className="cs-seat-row" role="row">
                      <span className={`cs-row-label ${prefRowSet.has(row) ? "pref" : ""} ${avoidRowSet.has(row) ? "avoid" : ""}`} role="rowheader">
                        {row}
                      </span>
                      {colList.map((col, idx) => {
                        const seat = byRowCol.get(`${row}:${col}`);
                        const isAisleAfter = aisleCols.has(col);
                        let cls = "cs-seat";
                        if (seat) {
                          if (recPrimary.has(seat.label)) cls += " recommended";
                          else if (recAlts.has(seat.label)) cls += " alternative";
                          else if (seat.status === "booked" || seat.status === "unavailable") cls += " booked";
                          else if (seat.status === "locked") cls += " locked";
                          if (seat.wheelchair) cls += " wheelchair";
                          if (prefSeatSet.has(seat.label.toUpperCase())) cls += " preferred-seat";
                          if (inspectedLabel === seat.label) cls += " inspecting";
                        }
                        const style = { ["--curve" as string]: `${curveFor(idx)}px`, ["--cat" as string]: seat ? categoryColor(seat.category) : undefined } as React.CSSProperties;
                        return (
                          <React.Fragment key={col}>
                            {seat ? (
                              <button
                                type="button"
                                className={cls}
                                style={style}
                                role="gridcell"
                                aria-label={`Seat ${seat.label}, ${seat.category}, ${formatPaisa(seat.price_paisa)}, ${statusText(seat)}${seat.wheelchair ? ", wheelchair space" : ""}${seat.couple_seat ? ", couple seat" : ""}${rankOfSeat.has(seat.label) ? `, in recommendation ${rankOfSeat.get(seat.label)}` : ""}`}
                                aria-pressed={inspectedLabel === seat.label}
                                onMouseEnter={(e) => showTip(seat, e.currentTarget)}
                                onMouseLeave={() => setHover(null)}
                                onFocus={(e) => showTip(seat, e.currentTarget)}
                                onBlur={() => setHover(null)}
                                onClick={() => clickSeat(seat)}
                              >
                                {seat.label}
                              </button>
                            ) : (
                              <div className="cs-seat-gap-cell" aria-hidden="true" />
                            )}
                            {isAisleAfter && <div className="cs-seat-aisle" aria-hidden="true" />}
                          </React.Fragment>
                        );
                      })}
                      <span className={`cs-row-label ${prefRowSet.has(row) ? "pref" : ""} ${avoidRowSet.has(row) ? "avoid" : ""}`} aria-hidden="true">
                        {row}
                      </span>
                    </div>
                    {aisleRows.has(row) && <div className="cs-row-aisle" />}
                  </React.Fragment>
                );
              })}
            </div>
            <div className="cs-exit" aria-hidden="true">
              Entry / Exit
            </div>
          </div>
        </div>
      </div>

      <div className="cs-legend">
        <span>
          <span className="cs-legend-dot" style={{ background: "var(--cs-seat-recommended)", boxShadow: "0 0 8px var(--cs-accent-gold-glow)" }} />
          Selected pick
        </span>
        <span>
          <span className="cs-legend-dot" style={{ background: "rgba(124,200,255,0.25)", borderColor: "var(--cs-seat-alternative)" }} />
          Other picks
        </span>
        <span>
          <span className="cs-legend-dot" style={{ background: "var(--cs-seat-available-top)", borderColor: "var(--cs-seat-available-border)" }} />
          Available
        </span>
        <span>
          <span className="cs-legend-dot" style={{ background: "repeating-linear-gradient(-45deg, rgba(255,122,133,0.5) 0 2px, transparent 2px 4px)", borderColor: "var(--cs-seat-locked)" }} />
          Held
        </span>
        <span>
          <span className="cs-legend-dot" style={{ background: "var(--cs-seat-booked)", borderColor: "var(--cs-border-strong)" }} />
          Sold
        </span>
        {seatMap.seats.some((s) => s.wheelchair) && (
          <span>
            <span className="cs-legend-dot" style={{ border: "1px dashed var(--cs-seat-wheelchair)" }} />
            Wheelchair
          </span>
        )}
        {categories.length > 1 &&
          categories.map((c) => (
            <span key={c} style={{ textTransform: "capitalize" }}>
              <span className="cs-legend-dot" style={{ height: 3, borderRadius: 2, background: categoryColor(c) }} />
              {c.replace(/-/g, " ")}
            </span>
          ))}
      </div>

      {hover &&
        createPortal(
        <div className="cs-seat-tip" style={{ left: hover.x, top: hover.y }} role="tooltip">
          <div className="cs-seat-tip-head">
            <strong>{hover.seat.label}</strong>
            <span className="cs-num" style={{ fontWeight: 700, color: "var(--cs-accent-gold)" }}>
              {formatPaisa(hover.seat.price_paisa)}
            </span>
          </div>
          <div className="cs-seat-tip-row">
            <span>Tier</span>
            <b>{hover.seat.category.replace(/-/g, " ")}</b>
          </div>
          <div className="cs-seat-tip-row">
            <span>Row</span>
            <b>
              {hover.seat.row.toUpperCase()} · {rowPosition(hover.seat.row.toUpperCase())} of {rowOrder.length} from screen
            </b>
          </div>
          <div className="cs-seat-tip-row">
            <span>Status</span>
            <b>{statusText(hover.seat)}</b>
          </div>
          {rankOfSeat.has(hover.seat.label) && (
            <div className="cs-seat-tip-row" style={{ color: "var(--cs-accent-gold)" }}>
              <span>Engine pick</span>
              <b style={{ color: "inherit" }}>#{rankOfSeat.get(hover.seat.label)}</b>
            </div>
          )}
          {(hover.seat.wheelchair || hover.seat.couple_seat) && (
            <div className="cs-seat-tip-row">
              <span>Note</span>
              <b>{hover.seat.wheelchair ? "Wheelchair space" : "Couple seat"}</b>
            </div>
          )}
        </div>,
          document.body
        )}
    </div>
  );
};
