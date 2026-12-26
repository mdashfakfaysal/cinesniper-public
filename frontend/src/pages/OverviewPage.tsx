import React, { useMemo, useState } from "react";
import { ArrowRight, Check, Gauge, Play, Plus, Radar, RefreshCw, ShieldAlert, Square, Ticket, Timer, Zap } from "lucide-react";
import type { BookingRecord, HealthResponse, Movie, Showtime, WatchlistRecord } from "../types";
import { api, formatPaisa } from "../api/client";
import type { QuickWatchFn } from "../App";
import { Countdown, MovieCard, isWatched } from "../components/MovieCard";
import { Backdrop, Poster, SimTag, errorText, useToast } from "../components/ui";
import { PAGE_PATHS, linkHandler, moviePath } from "../router";
import { daysUntil, formatClock, formatShortDate, formatStamp, todayDhaka } from "../lib/format";

interface Props {
  health: HealthResponse | null;
  watchlists: WatchlistRecord[];
  movies: Movie[];
  shows: Showtime[];
  bookings: BookingRecord[];
  onRefresh: () => Promise<void> | void;
  onQuickWatch: QuickWatchFn;
}

export const OverviewPage: React.FC<Props> = ({ health, watchlists, movies, shows, bookings, onRefresh, onQuickWatch }) => {
  const toast = useToast();
  const [busy, setBusy] = useState<string>("");
  const mon = health?.monitor;
  const activeWl = watchlists.filter((w) => w.status === "active");
  const today = todayDhaka();

  const showStats = useMemo(() => {
    const byMovie = new Map<string, { count: number; today: number; min: number }>();
    for (const s of shows) {
      const cur = byMovie.get(s.movie_id) ?? { count: 0, today: 0, min: Number.POSITIVE_INFINITY };
      cur.count += 1;
      if (s.date === today) cur.today += 1;
      if (s.min_price_paisa > 0) cur.min = Math.min(cur.min, s.min_price_paisa);
      byMovie.set(s.movie_id, cur);
    }
    return byMovie;
  }, [shows, today]);

  const nowShowing = useMemo(
    () => movies.filter((m) => m.is_now_showing).sort((a, b) => (showStats.get(b.id)?.count ?? 0) - (showStats.get(a.id)?.count ?? 0)),
    [movies, showStats]
  );
  const upcoming = useMemo(
    () =>
      movies
        .filter((m) => m.is_upcoming)
        .sort((a, b) => (a.local_release_date ?? a.release_date ?? "9999").localeCompare(b.local_release_date ?? b.release_date ?? "9999")),
    [movies]
  );
  const featured = nowShowing.find((m) => m.poster_url) ?? nowShowing[0];
  const featuredStats = featured ? showStats.get(featured.id) : undefined;

  const run = async (key: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(key);
    try {
      await fn();
      if (ok) toast(ok);
      await onRefresh();
    } catch (e) {
      toast(errorText(e), "error");
    } finally {
      setBusy("");
    }
  };

  const toggleMonitor = () =>
    run("monitor", () => (mon?.running ? api.stopMonitor() : api.startMonitor()), mon?.running ? "Monitor stopped." : "Monitor started.");
  const pollNow = () => run("poll", () => api.pollNow(), "Poll cycle complete.");
  const emergencyToggle = () =>
    run("estop", () => (mon?.emergency_stop ? api.clearEmergencyStop() : api.emergencyStop()), mon?.emergency_stop ? "Emergency stop cleared." : "EMERGENCY STOP engaged.");

  const latency = mon?.last_processing_latency_ms;
  const recentBookings = bookings.slice(0, 4);

  return (
    <div>
      <section className="cs-hero" aria-labelledby="hero-title">
        <Backdrop src={featured?.poster_url} />
        <div>
          <div className="cs-eyebrow">
            Mission control · Dhaka {formatClock(new Date().toISOString()).slice(0, 5)}
          </div>
          <h1 className="cs-hero-title" id="hero-title">
            Watching <em className="cs-num">{mon?.catalogue_counts.shows ?? shows.length}</em> showtimes across {mon?.catalogue_counts.venues ?? 9} branches.
          </h1>
          <p className="cs-hero-sub">
            {mon?.provider.display_name ?? "Connecting to provider…"} · {health?.timezone ?? "Asia/Dhaka"} ·{" "}
            {mon?.last_poll_at ? `last poll ${formatStamp(mon.last_poll_at)}` : "awaiting first poll"}
            {mon?.provider.is_simulated && (
              <>
                {" "}
                · <SimTag />
              </>
            )}
          </p>
          <div className="cs-row-actions">
            <button className="cs-btn cs-btn-primary" onClick={toggleMonitor} disabled={busy === "monitor" || !health}>
              {mon?.running ? <Square size={14} /> : <Play size={14} />}
              {mon?.running ? "Stop Monitor" : "Start Monitor"}
            </button>
            <button className="cs-btn" onClick={pollNow} disabled={busy === "poll" || !health}>
              <RefreshCw size={14} className={busy === "poll" ? "cs-spin" : ""} /> Poll Now
            </button>
            <button className="cs-btn cs-btn-danger" onClick={emergencyToggle} disabled={busy === "estop" || !health}>
              <ShieldAlert size={14} /> {mon?.emergency_stop ? "Clear Emergency Stop" : "Emergency Stop"}
            </button>
          </div>
        </div>
        {featured && (
          <a className="cs-hero-feature" href={moviePath(featured.id)} onClick={linkHandler(moviePath(featured.id))}>
            <span className="cs-hero-feature-label">Most screened now</span>
            <Poster movie={featured} eager />
            <span>
              <span style={{ display: "block", fontWeight: 600 }}>{featured.title}</span>
              <span className="cs-muted" style={{ fontSize: 12 }}>
                {featuredStats?.today ?? 0} shows today
                {featuredStats && Number.isFinite(featuredStats.min) ? ` · from ${formatPaisa(featuredStats.min)}` : ""}
              </span>
            </span>
          </a>
        )}
      </section>

      <div className="cs-grid-4">
        <div className="cs-card cs-kpi">
          <div className="cs-kpi-spark" style={{ background: mon?.running ? "var(--cs-status-ok)" : "var(--cs-status-warn)" }} />
          <div className="cs-kpi-label">
            <Radar size={13} /> Monitoring engine
          </div>
          <div className="cs-kpi-value" style={{ color: mon?.emergency_stop ? "var(--cs-status-danger)" : mon?.running ? "var(--cs-status-ok)" : "var(--cs-status-warn)" }}>
            {mon?.emergency_stop ? "Halted" : mon?.running ? "Active" : "Paused"}
          </div>
          <div className="cs-kpi-meta">
            Circuit {mon?.circuit_breaker.state ?? "—"} · {mon?.total_polls ?? 0} polls · {mon?.total_detections ?? 0} detections
          </div>
        </div>

        <a className="cs-card cs-kpi" href={PAGE_PATHS.watchlists} onClick={linkHandler(PAGE_PATHS.watchlists)} style={{ color: "inherit", textDecoration: "none" }}>
          <div className="cs-kpi-label">
            <Zap size={13} /> Active watchlists
          </div>
          <div className="cs-kpi-value">
            {activeWl.length}
            <small>/ {watchlists.length}</small>
          </div>
          <div className="cs-kpi-meta">{activeWl.length ? `${activeWl.filter((w) => w.matched_movie_id).length} matched to catalogue` : "Add one to start tracking a drop"}</div>
        </a>

        <div className="cs-card cs-kpi">
          <div className="cs-kpi-label">
            <Ticket size={13} /> Showtimes tracked
          </div>
          <div className="cs-kpi-value">{mon?.catalogue_counts.shows ?? 0}</div>
          <div className="cs-kpi-meta">
            {mon?.catalogue_counts.now_showing ?? 0} showing · {mon?.catalogue_counts.upcoming ?? 0} coming soon
          </div>
        </div>

        <div className="cs-card cs-kpi">
          <div className="cs-kpi-label">
            <Gauge size={13} /> Detection latency
          </div>
          <div className="cs-kpi-value">
            {latency ?? "—"}
            <small>ms</small>
          </div>
          <div className="cs-kpi-meta">
            Provider {mon?.last_provider_latency_ms ?? "—"} ms · RAM {health?.memory_mb ?? "—"} MB
          </div>
        </div>
      </div>

      {upcoming.length > 0 && (
        <>
          <div className="cs-section-head">
            <h2 className="cs-section-title">Coming soon</h2>
            <a className="cs-btn cs-btn-ghost cs-btn-sm" href={`${PAGE_PATHS.movies}?tab=upcoming`} onClick={linkHandler(`${PAGE_PATHS.movies}?tab=upcoming`)}>
              All {upcoming.length} <ArrowRight size={13} />
            </a>
          </div>
          <div className="cs-rail" role="list">
            {upcoming.map((m) => {
              const d = daysUntil(m.local_release_date ?? m.release_date);
              const watched = isWatched(m, watchlists);
              return (
                <div role="listitem" key={m.id}>
                  <MovieCard
                    movie={m}
                    corner={watched ? <span className="cs-badge cs-badge-ok" style={{ backdropFilter: "blur(6px)" }}><Check size={11} /> Watching</span> : undefined}
                    footer={
                      <>
                        <Countdown days={d} />
                        {watched ? (
                          <span className="cs-muted">{formatShortDate(m.local_release_date ?? m.release_date)}</span>
                        ) : (
                          <button className="cs-btn cs-btn-sm" onClick={() => onQuickWatch(m)} aria-label={`Watch ${m.title}`}>
                            <Plus size={12} /> Watch
                          </button>
                        )}
                      </>
                    }
                  />
                </div>
              );
            })}
          </div>
        </>
      )}

      {nowShowing.length > 0 && (
        <>
          <div className="cs-section-head">
            <h2 className="cs-section-title">Now showing</h2>
            <a className="cs-btn cs-btn-ghost cs-btn-sm" href={PAGE_PATHS.movies} onClick={linkHandler(PAGE_PATHS.movies)}>
              Explore showtimes <ArrowRight size={13} />
            </a>
          </div>
          <div className="cs-rail" role="list">
            {nowShowing.map((m) => {
              const st = showStats.get(m.id);
              return (
                <div role="listitem" key={m.id}>
                  <MovieCard
                    movie={m}
                    footer={
                      <>
                        <span>
                          <strong className="cs-num">{st?.count ?? 0}</strong> <span className="cs-muted">shows</span>
                        </span>
                        <span className="cs-num">{st && Number.isFinite(st.min) ? `from ${formatPaisa(st.min)}` : ""}</span>
                      </>
                    }
                  />
                </div>
              );
            })}
          </div>
        </>
      )}

      <div className="cs-grid-2" style={{ marginTop: "var(--cs-space-8)" }}>
        <div className="cs-card">
          <h2 className="cs-card-title">
            <span>
              <Radar size={15} color="var(--cs-accent-gold)" /> Detected releases & matches
            </span>
            <span className="cs-badge">{mon?.detected_releases?.length ?? 0}</span>
          </h2>
          {mon?.detected_releases?.length ? (
            <div className="cs-table-wrap">
              <table className="cs-table">
                <thead>
                  <tr>
                    <th>Movie</th>
                    <th>Show</th>
                    <th>Seats</th>
                    <th>State</th>
                  </tr>
                </thead>
                <tbody>
                  {mon.detected_releases.map((d, idx) => (
                    <tr key={idx}>
                      <td>
                        {d.is_simulated && <SimTag />} <strong>{d.movie_title}</strong>
                        <div className="cs-muted" style={{ fontSize: 11.5 }}>
                          {d.venue_name}
                        </div>
                      </td>
                      <td className="cs-num">
                        {formatShortDate(d.show_date)} {d.show_time}
                      </td>
                      <td>
                        <span className="cs-mono">{d.seats.join(", ")}</span>
                        <div className="cs-muted" style={{ fontSize: 11.5 }}>
                          {d.total_price_display}
                        </div>
                      </td>
                      <td>
                        <span className="cs-badge cs-badge-info">{d.state}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="cs-empty" style={{ padding: "24px 8px" }}>
              <Timer size={22} />
              <div>No release matches yet.</div>
              <div className="cs-muted" style={{ fontSize: 12.5 }}>
                Add a watchlist, or test the pipeline with Dry-Run mode in{" "}
                <a href={PAGE_PATHS.settings} onClick={linkHandler(PAGE_PATHS.settings)}>
                  Settings
                </a>
                .
              </div>
            </div>
          )}
        </div>

        <div className="cs-card">
          <h2 className="cs-card-title">
            <span>
              <Ticket size={15} color="var(--cs-accent-gold)" /> Booking pipeline
            </span>
            <a className="cs-btn cs-btn-sm" href={PAGE_PATHS.bookings} onClick={linkHandler(PAGE_PATHS.bookings)}>
              Open Booking Center
            </a>
          </h2>
          {recentBookings.length ? (
            <div className="cs-stack">
              {recentBookings.map((b) => (
                <a
                  key={b.id}
                  href={PAGE_PATHS.bookings}
                  onClick={linkHandler(PAGE_PATHS.bookings)}
                  style={{ display: "flex", alignItems: "center", gap: 12, color: "inherit", textDecoration: "none" }}
                >
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontWeight: 600, display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                      {b.is_simulated && <SimTag />}
                      {b.movie_title}
                    </div>
                    <div className="cs-muted" style={{ fontSize: 12 }}>
                      {b.venue_name} · {formatShortDate(b.show_date)} {b.show_time} · <span className="cs-mono">{b.seat_labels.join(", ") || "—"}</span>
                    </div>
                  </div>
                  <span className={`cs-badge ${b.state === "BOOKING_CONFIRMED" ? "cs-badge-ok" : b.state.startsWith("FAILED") ? "cs-badge-danger" : "cs-badge-warn"}`}>
                    {b.state.replace(/_/g, " ")}
                  </span>
                </a>
              ))}
            </div>
          ) : (
            <div className="cs-empty" style={{ padding: "24px 8px" }}>
              <Ticket size={22} />
              <div>No booking workflows yet.</div>
              <div className="cs-muted" style={{ fontSize: 12.5 }}>
                When a watchlist matches an open showtime, the prepared seats appear here.
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
