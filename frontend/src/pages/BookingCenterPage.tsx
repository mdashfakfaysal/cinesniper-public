import React, { useMemo, useState } from "react";
import { Armchair, CalendarDays, CheckCircle2, ExternalLink, MapPin, Ticket, XCircle } from "lucide-react";
import type { BookingRecord, Movie } from "../types";
import { api } from "../api/client";
import { BookingTimeline, TERMINAL, stateLabel } from "../components/BookingTimeline";
import { Poster, SimTag, errorText, useToast } from "../components/ui";
import { formatShortDate, formatStamp } from "../lib/format";

interface Props {
  bookings: BookingRecord[];
  movies: Movie[];
  onRefresh: () => Promise<void> | void;
}

const MODE_LABEL: Record<string, string> = {
  instant_alert: "Mode A · Alert",
  assisted_booking: "Mode B · Assisted",
  auto_purchase: "Mode C · Auto",
};

export const BookingCenterPage: React.FC<Props> = ({ bookings, movies, onRefresh }) => {
  const toast = useToast();
  const [refInput, setRefInput] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState<"all" | "open" | "closed">("all");
  const [confirmCancel, setConfirmCancel] = useState<string | null>(null);

  const moviesById = useMemo(() => new Map(movies.map((m) => [m.id, m])), [movies]);
  const moviesByTitle = useMemo(() => new Map(movies.map((m) => [m.title.toLowerCase(), m])), [movies]);
  const movieFor = (b: BookingRecord) => (b.movie_id && moviesById.get(b.movie_id)) || moviesByTitle.get(b.movie_title.toLowerCase()) || null;

  const cancel = async (b: BookingRecord) => {
    if (confirmCancel !== b.id) {
      setConfirmCancel(b.id);
      window.setTimeout(() => setConfirmCancel((c) => (c === b.id ? null : c)), 3500);
      return;
    }
    try {
      await api.cancelBooking(b.id);
      toast(`Cancelled workflow for “${b.movie_title}”.`);
      setConfirmCancel(null);
      await onRefresh();
    } catch (e) {
      toast(errorText(e), "error");
    }
  };

  const confirm = async (id: string) => {
    try {
      await api.confirmBooking(id, refInput[id] || "");
      toast("Booking reference recorded.");
      await onRefresh();
    } catch (e) {
      toast(errorText(e), "error");
    }
  };

  const open = bookings.filter((b) => !TERMINAL.has(b.state));
  const closed = bookings.filter((b) => TERMINAL.has(b.state));
  const visible = filter === "open" ? open : filter === "closed" ? closed : bookings;
  const confirmedSpend = bookings.filter((b) => b.state === "BOOKING_CONFIRMED" && !b.is_simulated).reduce((a, b) => a + b.total_price_paisa, 0);

  return (
    <div>
      <div className="cs-header">
        <div>
          <div className="cs-eyebrow">Acquisition pipeline</div>
          <h1 className="cs-page-title">
            Booking <em>Center</em>
          </h1>
          <p className="cs-page-sub">Durable booking workflows, official checkout handoff and verified references. Payment authorization (OTP / 3-D Secure / PIN) always stays with you.</p>
        </div>
        {bookings.length > 0 && (
          <div className="cs-segment" role="group" aria-label="Filter bookings">
            <button aria-pressed={filter === "all"} onClick={() => setFilter("all")}>
              All <span className="cs-segment-count">{bookings.length}</span>
            </button>
            <button aria-pressed={filter === "open"} onClick={() => setFilter("open")}>
              In progress <span className="cs-segment-count">{open.length}</span>
            </button>
            <button aria-pressed={filter === "closed"} onClick={() => setFilter("closed")}>
              Closed <span className="cs-segment-count">{closed.length}</span>
            </button>
          </div>
        )}
      </div>

      {bookings.length > 0 && (
        <div className="cs-grid-4">
          <div className="cs-card cs-kpi">
            <div className="cs-kpi-label">In progress</div>
            <div className="cs-kpi-value">{open.length}</div>
          </div>
          <div className="cs-card cs-kpi">
            <div className="cs-kpi-label">Awaiting you</div>
            <div className="cs-kpi-value" style={{ color: "var(--cs-accent-gold)" }}>
              {bookings.filter((b) => b.state === "AWAITING_AUTHORIZATION").length}
            </div>
          </div>
          <div className="cs-card cs-kpi">
            <div className="cs-kpi-label">Confirmed</div>
            <div className="cs-kpi-value" style={{ color: "var(--cs-status-ok)" }}>
              {bookings.filter((b) => b.state === "BOOKING_CONFIRMED").length}
            </div>
          </div>
          <div className="cs-card cs-kpi">
            <div className="cs-kpi-label">Confirmed spend (live)</div>
            <div className="cs-kpi-value">৳{Math.floor(confirmedSpend / 100).toLocaleString()}</div>
            <div className="cs-kpi-meta">Simulated bookings excluded</div>
          </div>
        </div>
      )}

      <div className="cs-stack" style={{ gap: "var(--cs-space-4)" }}>
        {visible.map((b) => {
          const movie = movieFor(b);
          const stateCls = b.state === "BOOKING_CONFIRMED" ? "cs-badge-ok" : b.state.startsWith("FAILED") || b.state === "CANCELLED" || b.state === "EXPIRED" ? "cs-badge-danger" : "cs-badge-warn";
          return (
            <article className={`cs-card cs-booking ${b.is_simulated ? "sim" : ""}`} key={b.id}>
              <Poster movie={movie} title={b.movie_title} />
              <div style={{ minWidth: 0 }}>
                <div className="cs-booking-head">
                  <div style={{ minWidth: 0 }}>
                    <h2 className="cs-booking-title">
                      {b.is_simulated && <SimTag />}
                      {b.movie_title}
                    </h2>
                    <div className="cs-wl-facts" style={{ marginTop: 8 }}>
                      <span>
                        <MapPin size={12} /> {b.venue_name}
                      </span>
                      <span>
                        <CalendarDays size={12} /> {formatShortDate(b.show_date)} · <strong className="cs-num">{b.show_time}</strong> · {b.show_format}
                      </span>
                      <span>
                        <Armchair size={12} /> <span className="cs-mono">{b.seat_labels.join(", ") || "None"}</span> {b.seat_category && `(${b.seat_category})`}
                      </span>
                    </div>
                  </div>
                  <div className="cs-booking-price">
                    <span className="cs-num">{b.total_price_display}</span>
                    <small>{b.ticket_count} ticket{b.ticket_count === 1 ? "" : "s"}</small>
                  </div>
                </div>

                <div className="cs-row-actions" style={{ marginTop: 12 }}>
                  <span className={`cs-badge ${stateCls}`}>{stateLabel(b.state)}</span>
                  <span className="cs-badge cs-badge-info">{MODE_LABEL[b.mode] ?? b.mode}</span>
                  <span className="cs-muted" style={{ fontSize: 11.5 }}>
                    Updated {formatStamp(b.updated_at)}
                  </span>
                </div>

                <BookingTimeline booking={b} />

                {b.failure_reason && (
                  <div className="cs-banner cs-banner-danger" style={{ margin: "12px 0 0" }}>
                    <span>Reason: {b.failure_reason}</span>
                  </div>
                )}
                {b.provider_reference && (
                  <div className="cs-banner cs-banner-ok" style={{ margin: "12px 0 0" }}>
                    <CheckCircle2 size={15} />
                    <span>
                      Provider reference <strong className="cs-mono">{b.provider_reference}</strong>
                    </span>
                  </div>
                )}

                <div className="cs-row-actions" style={{ marginTop: 14 }}>
                  {b.checkout_url && (
                    <a className="cs-btn cs-btn-sm cs-btn-primary" href={b.checkout_url} target="_blank" rel="noreferrer">
                      <ExternalLink size={12} /> Open official checkout
                    </a>
                  )}
                  {b.state === "AWAITING_AUTHORIZATION" && !b.is_simulated && (
                    <>
                      <input
                        className="cs-input"
                        style={{ width: 230 }}
                        aria-label="STAR Cineplex booking reference"
                        placeholder="STAR Cineplex booking ref"
                        value={refInput[b.id] || ""}
                        onChange={(e) => setRefInput({ ...refInput, [b.id]: e.target.value })}
                      />
                      <button className="cs-btn cs-btn-sm" onClick={() => confirm(b.id)} disabled={!refInput[b.id]?.trim()}>
                        <CheckCircle2 size={12} /> Mark confirmed
                      </button>
                    </>
                  )}
                  {b.state === "AWAITING_AUTHORIZATION" && b.is_simulated && (
                    <span className="cs-muted" style={{ fontSize: 12 }}>
                      Simulated bookings cannot be confirmed.
                    </span>
                  )}
                  {!TERMINAL.has(b.state) && (
                    <button className="cs-btn cs-btn-sm cs-btn-danger" onClick={() => cancel(b)}>
                      <XCircle size={12} /> {confirmCancel === b.id ? "Confirm cancel" : "Cancel"}
                    </button>
                  )}
                </div>
              </div>
            </article>
          );
        })}
        {!bookings.length && (
          <div className="cs-card cs-empty" style={{ padding: "48px 24px" }}>
            <Ticket size={30} />
            <div className="cs-empty-title" style={{ fontSize: 26 }}>
              No booking workflows yet
            </div>
            <div style={{ maxWidth: 480 }}>When a watchlist matches an open showtime, CineSniper prepares the optimal seats and the full state timeline appears here.</div>
          </div>
        )}
        {bookings.length > 0 && !visible.length && <div className="cs-card cs-empty">Nothing in this view.</div>}
      </div>
    </div>
  );
};
