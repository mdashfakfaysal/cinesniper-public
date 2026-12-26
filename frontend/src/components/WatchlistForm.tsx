import React from "react";
import { X } from "lucide-react";
import type { BookingMode, Venue, WatchlistRecord } from "../types";
import { splitCsv } from "../lib/format";
import { Stepper, Switch } from "./ui";

/** Editable, string-friendly representation of a watchlist. */
export interface WatchlistDraft {
  movie_title: string;
  alternative_titles: string;
  preferred_branches: string[];
  preferred_dates: string;
  preferred_showtimes: string;
  ticket_count: number;
  max_total_budget_bdt: number;
  preferred_seat_category: string;
  preferred_rows: string;
  prohibited_rows: string;
  opening_day_only: boolean;
  first_available_screening: boolean;
  require_adjacent: boolean;
  booking_mode: BookingMode;
  expires_at: string;
}

export function defaultDraft(venues: Venue[], title = ""): WatchlistDraft {
  const finlay = venues.find((v) => /finlay/i.test(v.name));
  return {
    movie_title: title,
    alternative_titles: "",
    preferred_branches: [finlay?.name ?? "Finlay Square"],
    preferred_dates: "",
    preferred_showtimes: "17:00-22:00",
    ticket_count: 2,
    max_total_budget_bdt: 1500,
    preferred_seat_category: "",
    preferred_rows: "",
    prohibited_rows: "A,B",
    opening_day_only: true,
    first_available_screening: true,
    require_adjacent: true,
    booking_mode: "assisted_booking",
    expires_at: "",
  };
}

export function draftFromRecord(w: WatchlistRecord): WatchlistDraft {
  return {
    movie_title: w.movie_title,
    alternative_titles: w.alternative_titles.join(", "),
    preferred_branches: [...w.preferred_branches],
    preferred_dates: w.preferred_dates.join(", "),
    preferred_showtimes: w.preferred_showtimes.join(", "),
    ticket_count: w.ticket_count,
    max_total_budget_bdt: w.max_total_budget_bdt,
    preferred_seat_category: w.preferred_seat_category ?? "",
    preferred_rows: w.preferred_rows.join(", "),
    prohibited_rows: w.prohibited_rows.join(", "),
    opening_day_only: w.opening_day_only,
    first_available_screening: w.first_available_screening,
    require_adjacent: w.require_adjacent,
    booking_mode: w.booking_mode,
    expires_at: (w.expires_at ?? "").slice(0, 10),
  };
}

const upperCsv = (s: string) => splitCsv(s).map((x) => x.toUpperCase());

/** Payload shape accepted by both WatchlistCreate and WatchlistUpdate. */
export function draftToPayload(d: WatchlistDraft): Record<string, unknown> {
  return {
    movie_title: d.movie_title.trim(),
    alternative_titles: splitCsv(d.alternative_titles),
    preferred_branches: d.preferred_branches,
    preferred_dates: splitCsv(d.preferred_dates),
    opening_day_only: d.opening_day_only,
    first_available_screening: d.first_available_screening,
    preferred_showtimes: splitCsv(d.preferred_showtimes),
    ticket_count: d.ticket_count,
    max_total_budget_bdt: d.max_total_budget_bdt,
    preferred_seat_category: d.preferred_seat_category || null,
    preferred_rows: upperCsv(d.preferred_rows),
    prohibited_rows: upperCsv(d.prohibited_rows),
    require_adjacent: d.require_adjacent,
    booking_mode: d.booking_mode,
    expires_at: d.expires_at || null,
  };
}

/** Only the fields that differ from the stored record — a minimal PATCH body. */
export function diffPayload(original: WatchlistRecord, d: WatchlistDraft): Record<string, unknown> {
  const before = draftToPayload(draftFromRecord(original));
  const after = draftToPayload(d);
  const patch: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(after)) {
    if (JSON.stringify(v) !== JSON.stringify(before[k])) patch[k] = v;
  }
  return patch;
}

const MODES: Array<{ id: BookingMode; letter: string; name: string; desc: string }> = [
  { id: "instant_alert", letter: "A", name: "Instant alert", desc: "Notify the moment a matching show opens. You book." },
  { id: "assisted_booking", letter: "B", name: "Assisted", desc: "Pick the best seats and hand you the official checkout. Recommended." },
  { id: "auto_purchase", letter: "C", name: "Auto-purchase", desc: "Gated by provider compliance & spend caps. Payment auth always stays with you." },
];

const CATEGORIES = ["regular", "premium", "semi-recliner", "recliner", "vip", "royal"];

/** A branch token may be a venue id, short code, full name, or the leading part of the name ("Finlay Square"). */
export function matchesVenue(token: string, v: Venue): boolean {
  const t = token.trim().toLowerCase();
  if (!t) return false;
  const name = v.name.toLowerCase();
  return t === v.id.toLowerCase() || t === name || t === v.short_code.toLowerCase() || name.startsWith(`${t},`);
}

export const WatchlistForm: React.FC<{
  draft: WatchlistDraft;
  onChange: (d: WatchlistDraft) => void;
  venues: Venue[];
  idPrefix: string;
}> = ({ draft, onChange, venues, idPrefix }) => {
  const set = <K extends keyof WatchlistDraft>(k: K, v: WatchlistDraft[K]) => onChange({ ...draft, [k]: v });
  const id = (s: string) => `${idPrefix}-${s}`;

  const toggleVenue = (v: Venue) => {
    const selected = draft.preferred_branches.some((t) => matchesVenue(t, v));
    set(
      "preferred_branches",
      selected ? draft.preferred_branches.filter((t) => !matchesVenue(t, v)) : [...draft.preferred_branches, v.name]
    );
  };
  const unknownBranches = draft.preferred_branches.filter((t) => !venues.some((v) => matchesVenue(t, v)));

  return (
    <div>
      <section className="cs-form-section">
        <h3 className="cs-form-section-title">
          <b>1</b> The film
        </h3>
        <div className="cs-form-grid">
          <div className="cs-field cs-field-full">
            <label htmlFor={id("title")}>Movie title *</label>
            <input id={id("title")} className="cs-input" required value={draft.movie_title} onChange={(e) => set("movie_title", e.target.value)} placeholder="Avengers: Doomsday" />
          </div>
          <div className="cs-field cs-field-full">
            <label htmlFor={id("alt")}>Alternative titles</label>
            <input id={id("alt")} className="cs-input" value={draft.alternative_titles} onChange={(e) => set("alternative_titles", e.target.value)} placeholder="Doomsday, Avengers 5" />
            <div className="cs-field-hint">Comma separated. Helps fuzzy-match local or Bangla catalogue names.</div>
          </div>
        </div>
      </section>

      <section className="cs-form-section">
        <h3 className="cs-form-section-title">
          <b>2</b> Where & when
        </h3>
        <div className="cs-field" style={{ marginBottom: 16 }}>
          <span className="cs-field-label">Preferred branches {draft.preferred_branches.length === 0 && <span className="cs-muted">· any branch</span>}</span>
          <div className="cs-chips">
            {venues.map((v) => (
              <button type="button" key={v.id} className="cs-chip" aria-pressed={draft.preferred_branches.some((t) => matchesVenue(t, v))} onClick={() => toggleVenue(v)} title={v.name}>
                {v.short_code} · {v.name.replace(/^STAR Cineplex\s*/i, "")}
              </button>
            ))}
            {unknownBranches.map((t) => (
              <span key={t} className="cs-chip cs-chip-static" aria-pressed="true" style={{ color: "var(--cs-text-inverse)", background: "var(--cs-accent-gold)", borderColor: "var(--cs-accent-gold)" }}>
                {t}
                <button type="button" className="cs-chip-x" aria-label={`Remove ${t}`} onClick={() => set("preferred_branches", draft.preferred_branches.filter((x) => x !== t))}>
                  <X size={10} />
                </button>
              </span>
            ))}
          </div>
        </div>
        <div className="cs-form-grid">
          <div className="cs-field">
            <label htmlFor={id("times")}>Showtime windows</label>
            <input id={id("times")} className="cs-input" value={draft.preferred_showtimes} onChange={(e) => set("preferred_showtimes", e.target.value)} placeholder="17:00-22:00, 19:30" />
          </div>
          <div className="cs-field">
            <label htmlFor={id("dates")}>Specific dates</label>
            <input id={id("dates")} className="cs-input" value={draft.preferred_dates} onChange={(e) => set("preferred_dates", e.target.value)} placeholder="2026-12-18" />
          </div>
          <div className="cs-field">
            <label htmlFor={id("exp")}>Auto-expire on</label>
            <input id={id("exp")} className="cs-input" type="date" value={draft.expires_at} onChange={(e) => set("expires_at", e.target.value)} />
          </div>
          <div className="cs-field" style={{ display: "flex", flexDirection: "column", gap: 10, justifyContent: "flex-end" }}>
            <Switch checked={draft.opening_day_only} onChange={(v) => set("opening_day_only", v)} label="Opening day only" />
            <Switch checked={draft.first_available_screening} onChange={(v) => set("first_available_screening", v)} label="First available screening" />
          </div>
        </div>
      </section>

      <section className="cs-form-section">
        <h3 className="cs-form-section-title">
          <b>3</b> Seats & budget
        </h3>
        <div className="cs-form-grid">
          <div className="cs-field">
            <span className="cs-field-label">Tickets</span>
            <Stepper value={draft.ticket_count} min={1} max={10} onChange={(v) => set("ticket_count", v)} label="tickets" />
          </div>
          <div className="cs-field">
            <label htmlFor={id("budget")}>Max total budget (৳ BDT)</label>
            <input
              id={id("budget")}
              className="cs-input cs-num"
              type="number"
              min={100}
              max={50000}
              step={50}
              value={draft.max_total_budget_bdt}
              onChange={(e) => set("max_total_budget_bdt", Number(e.target.value))}
            />
            <div className="cs-field-hint">≈ ৳{Math.round(draft.max_total_budget_bdt / Math.max(1, draft.ticket_count)).toLocaleString()} per seat</div>
          </div>
          <div className="cs-field">
            <label htmlFor={id("cat")}>Seat tier</label>
            <select id={id("cat")} className="cs-select" value={draft.preferred_seat_category} onChange={(e) => set("preferred_seat_category", e.target.value)}>
              <option value="">Any within budget</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c.replace("-", " ").replace(/\b\w/g, (x) => x.toUpperCase())}
                </option>
              ))}
              {draft.preferred_seat_category && !CATEGORIES.includes(draft.preferred_seat_category) && (
                <option value={draft.preferred_seat_category}>{draft.preferred_seat_category}</option>
              )}
            </select>
          </div>
          <div className="cs-field" style={{ display: "flex", alignItems: "flex-end", paddingBottom: 8 }}>
            <Switch checked={draft.require_adjacent} onChange={(v) => set("require_adjacent", v)} label="Seats side by side" />
          </div>
          <div className="cs-field">
            <label htmlFor={id("prefrows")}>Preferred rows</label>
            <input id={id("prefrows")} className="cs-input cs-mono" value={draft.preferred_rows} onChange={(e) => set("preferred_rows", e.target.value)} placeholder="F, G, H" />
          </div>
          <div className="cs-field">
            <label htmlFor={id("avoidrows")}>Avoid rows</label>
            <input id={id("avoidrows")} className="cs-input cs-mono" value={draft.prohibited_rows} onChange={(e) => set("prohibited_rows", e.target.value)} placeholder="A, B" />
          </div>
        </div>
      </section>

      <section className="cs-form-section">
        <h3 className="cs-form-section-title">
          <b>4</b> Booking mode
        </h3>
        <div className="cs-mode-grid" role="radiogroup" aria-label="Booking mode">
          {MODES.map((m) => (
            <button
              type="button"
              key={m.id}
              className="cs-mode-card"
              role="radio"
              aria-checked={draft.booking_mode === m.id}
              aria-pressed={draft.booking_mode === m.id}
              onClick={() => set("booking_mode", m.id)}
            >
              <span className="cs-mode-letter">{m.letter}</span>
              <strong>{m.name}</strong>
              <span>{m.desc}</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
};
