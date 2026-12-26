import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, Armchair, BarChart3, BookmarkCheck, Crosshair, Film, Settings, ShieldAlert, ShieldCheck, Ticket } from "lucide-react";
import { api, hasDashboardToken, lockDashboard, subscribeToDashboardLock } from "./api/client";
import type { BookingRecord, HealthResponse, Movie, Showtime, Venue, WatchlistRecord } from "./types";
import { PAGE_PATHS, linkHandler, navigate, seatsPath, useRoute, type PageId } from "./router";
import { SimTag, ToastProvider, errorText, useToast } from "./components/ui";
import { UnlockScreen } from "./components/UnlockScreen";
import { OverviewPage } from "./pages/OverviewPage";
import { MovieExplorerPage } from "./pages/MovieExplorerPage";
import { WatchlistManagerPage } from "./pages/WatchlistManagerPage";
import { SeatIntelligencePage } from "./pages/SeatIntelligencePage";
import { BookingCenterPage } from "./pages/BookingCenterPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { SettingsPage } from "./pages/SettingsPage";

const NAV_ITEMS: ReadonlyArray<{ id: PageId; label: string; short: string; icon: typeof Activity; group: "Operate" | "System" }> = [
  { id: "overview", label: "Overview", short: "Home", icon: Activity, group: "Operate" },
  { id: "movies", label: "Movie Explorer", short: "Movies", icon: Film, group: "Operate" },
  { id: "watchlists", label: "Watchlists", short: "Watch", icon: BookmarkCheck, group: "Operate" },
  { id: "seats", label: "Seat Intelligence", short: "Seats", icon: Armchair, group: "Operate" },
  { id: "bookings", label: "Booking Center", short: "Bookings", icon: Ticket, group: "Operate" },
  { id: "analytics", label: "Analytics", short: "Stats", icon: BarChart3, group: "System" },
  { id: "settings", label: "Settings", short: "Settings", icon: Settings, group: "System" },
];

export interface QuickWatchFn {
  (movie: Movie, branch?: string): Promise<void>;
}

const Brand: React.FC = () => (
  <a className="cs-brand" href="/" onClick={linkHandler("/")} aria-label="CineSniper home">
    <span className="cs-brand-mark" aria-hidden="true">
      <Crosshair size={18} strokeWidth={2.4} />
    </span>
    <span>
      <span className="cs-brand-title">CineSniper</span>
      <span className="cs-brand-sub" style={{ display: "block" }}>
        STAR Cineplex · BD
      </span>
    </span>
  </a>
);

const Shell: React.FC = () => {
  const route = useRoute();
  const toast = useToast();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [venues, setVenues] = useState<Venue[]>([]);
  const [movies, setMovies] = useState<Movie[]>([]);
  const [shows, setShows] = useState<Showtime[]>([]);
  const [watchlists, setWatchlists] = useState<WatchlistRecord[]>([]);
  const [bookings, setBookings] = useState<BookingRecord[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [apiError, setApiError] = useState<string>("");
  const [estopBusy, setEstopBusy] = useState(false);

  const refreshAll = useCallback(async () => {
    try {
      const [h, v, m, s, w, b] = await Promise.all([
        api.getHealth(),
        api.getVenues(),
        api.getMovies(),
        api.getShows(),
        api.getWatchlists(),
        api.getBookings(),
      ]);
      setHealth(h);
      setVenues(v);
      setMovies(m);
      setShows(s);
      setWatchlists(w);
      setBookings(b);
      setApiError("");
    } catch (e) {
      setApiError(String(e));
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void refreshAll();
    const timer = window.setInterval(() => void refreshAll(), 15000);
    return () => window.clearInterval(timer);
  }, [refreshAll]);

  const mon = health?.monitor;
  const isSimulated = !!mon?.provider.is_simulated;
  const estopEngaged = !!mon?.emergency_stop;

  const toggleEmergency = async () => {
    setEstopBusy(true);
    try {
      if (estopEngaged) {
        await api.clearEmergencyStop();
        toast("Emergency stop cleared. Restart the monitor when ready.");
      } else {
        await api.emergencyStop();
        toast("EMERGENCY STOP engaged — monitoring halted, booking orchestration blocked.", "error");
      }
      await refreshAll();
    } catch (e) {
      toast(errorText(e), "error");
    } finally {
      setEstopBusy(false);
    }
  };

  const quickWatch: QuickWatchFn = useCallback(
    async (movie, branch) => {
      try {
        await api.createWatchlist({
          movie_title: movie.title,
          preferred_branches: branch ? [branch] : [],
          ticket_count: 2,
          max_total_budget_bdt: 1500,
          opening_day_only: movie.is_upcoming,
          booking_mode: "assisted_booking",
        });
        toast(`Watching “${movie.title}”. Fine-tune it in Watchlists.`);
        await refreshAll();
      } catch (e) {
        toast(errorText(e), "error");
      }
    },
    [refreshAll, toast]
  );

  const inspectSeats = useCallback((showId: string) => navigate(seatsPath(showId)), []);

  const current = NAV_ITEMS.find((n) => n.id === route.page) ?? NAV_ITEMS[0];
  useEffect(() => {
    document.title = `${current.label} · CineSniper`;
  }, [current.label]);

  const activeWatchCount = useMemo(() => watchlists.filter((w) => w.status === "active").length, [watchlists]);
  const openBookingCount = useMemo(
    () => bookings.filter((b) => !["BOOKING_CONFIRMED", "CANCELLED", "EXPIRED", "FAILED_TERMINAL"].includes(b.state)).length,
    [bookings]
  );
  const counts: Partial<Record<PageId, number>> = { watchlists: activeWatchCount, bookings: openBookingCount };

  const engineState = estopEngaged ? "danger" : mon?.running ? "ok" : "warn";
  const engineLabel = estopEngaged ? "Emergency stop" : mon?.running ? "Monitoring live" : loaded ? "Monitor paused" : "Connecting…";

  const estopButton = (compact = false) => (
    <button
      className={`cs-estop ${estopEngaged ? "engaged clear" : ""}`}
      onClick={toggleEmergency}
      disabled={estopBusy || !health}
      aria-label={estopEngaged ? "Clear emergency stop" : "Emergency stop: halt monitoring and block all bookings"}
    >
      {estopEngaged ? <ShieldCheck size={15} /> : <ShieldAlert size={15} />}
      {estopEngaged ? (compact ? "Clear stop" : "Clear Emergency Stop") : compact ? "E-Stop" : "Emergency Stop"}
    </button>
  );

  return (
    <div className="cs-shell">
      <aside className="cs-sidebar" aria-label="Sidebar">
        <Brand />
        <nav className="cs-nav" aria-label="Primary">
          {(["Operate", "System"] as const).map((group) => (
            <React.Fragment key={group}>
              <div className="cs-nav-label">{group}</div>
              {NAV_ITEMS.filter((n) => n.group === group).map(({ id, label, icon: Icon }) => (
                <a
                  key={id}
                  href={PAGE_PATHS[id]}
                  onClick={linkHandler(PAGE_PATHS[id])}
                  className={`cs-nav-btn ${route.page === id ? "active" : ""}`}
                  aria-current={route.page === id ? "page" : undefined}
                >
                  <Icon size={16} />
                  <span>{label}</span>
                  {!!counts[id] && <span className="cs-nav-count">{counts[id]}</span>}
                </a>
              ))}
            </React.Fragment>
          ))}
        </nav>

        <div className="cs-engine" aria-live="polite">
          <div className="cs-engine-row">
            <span style={{ display: "inline-flex", alignItems: "center", gap: 8, color: "var(--cs-text-primary)", fontWeight: 600 }}>
              <span className={`cs-pulse ${engineState}`} />
              {engineLabel}
            </span>
          </div>
          <div className="cs-engine-row">
            <span>Provider</span>
            {isSimulated ? <SimTag /> : <span className="cs-badge cs-badge-ok">LIVE API</span>}
          </div>
          <div className="cs-engine-row">
            <span>Polls · Errors</span>
            <span className="cs-num">
              {mon?.total_polls ?? 0} · {mon?.total_errors ?? 0}
            </span>
          </div>
          {estopButton()}
        </div>
      </aside>

      <header className="cs-topbar">
        <Brand />
        <div className="cs-topbar-actions">
          {isSimulated ? <SimTag /> : <span className={`cs-pulse ${engineState}`} title={engineLabel} />}
          {estopButton(true)}
        </div>
      </header>

      <main className="cs-main" id="main">
        <div className="cs-main-inner">
          {apiError && (
            <div className="cs-banner cs-banner-danger" role="alert">
              <span>Backend unreachable ({apiError}). Ensure the CineSniper API is running on 127.0.0.1:8420.</span>
              <button className="cs-btn cs-btn-sm" onClick={() => void refreshAll()}>
                Retry
              </button>
            </div>
          )}
          {estopEngaged && (
            <div className="cs-banner cs-banner-danger" role="alert">
              <ShieldAlert size={16} />
              <span>
                <strong>EMERGENCY STOP ENGAGED.</strong> Monitoring is halted and all booking orchestration is blocked until cleared.
              </span>
              <button className="cs-btn cs-btn-sm" onClick={toggleEmergency} disabled={estopBusy}>
                Clear
              </button>
            </div>
          )}
          {isSimulated && (
            <div className="cs-banner-sim" role="status">
              <SimTag />
              <span>
                {import.meta.env.MODE === "demo" ? <>Interactive demo · Try <a href="/seats" onClick={linkHandler("/seats")}>Seat Intelligence</a> or add a watch. Refresh to reset. No real bookings.</> : <><strong>DRY-RUN MODE ACTIVE.</strong> Data comes from local deterministic fixtures. No live bookings or charges can occur.</>}
              </span>
            </div>
          )}

          <div className="cs-page" key={route.page}>
            {route.page === "overview" && (
              <OverviewPage health={health} watchlists={watchlists} movies={movies} shows={shows} bookings={bookings} onRefresh={refreshAll} onQuickWatch={quickWatch} />
            )}
            {route.page === "movies" && (
              <MovieExplorerPage
                movies={movies}
                venues={venues}
                shows={shows}
                watchlists={watchlists}
                openMovieId={route.movieId}
                loaded={loaded}
                onQuickWatch={quickWatch}
                onInspectSeats={inspectSeats}
              />
            )}
            {route.page === "watchlists" && (
              <WatchlistManagerPage
                watchlists={watchlists}
                venues={venues}
                movies={movies}
                onRefresh={refreshAll}
                prefillTitle={health ? route.search.get("new") : null}
              />
            )}
            {route.page === "seats" && <SeatIntelligencePage shows={shows} movies={movies} venues={venues} initialShowId={route.showId} />}
            {route.page === "bookings" && <BookingCenterPage bookings={bookings} movies={movies} onRefresh={refreshAll} />}
            {route.page === "analytics" && <AnalyticsPage health={health} />}
            {route.page === "settings" && (
              import.meta.env.MODE === "demo" ? <section className="cs-card" style={{padding:24}}><h2>Demo settings</h2><p>Notifications, credentials and checkout are disabled. Run CineSniper locally to configure your monitor.</p><a href="https://github.com/mdashfakfaysal/cinesniper-public#readme">View setup guide ↗</a></section> : <SettingsPage onRefresh={refreshAll} onLock={hasDashboardToken() ? lockDashboard : undefined} />
            )}
          </div>
        </div>
      </main>

      <nav className="cs-tabbar" aria-label="Primary mobile">
        {NAV_ITEMS.map(({ id, short, icon: Icon }) => (
          <a
            key={id}
            href={PAGE_PATHS[id]}
            onClick={linkHandler(PAGE_PATHS[id])}
            className={`cs-tab ${route.page === id ? "active" : ""}`}
            aria-current={route.page === id ? "page" : undefined}
          >
            <Icon size={19} />
            <span>{short}</span>
          </a>
        ))}
      </nav>
    </div>
  );
};

export const App: React.FC = () => {
  const [locked, setLocked] = useState(false);

  useEffect(() => subscribeToDashboardLock(() => setLocked(true)), []);

  if (locked) return <UnlockScreen onUnlock={() => setLocked(false)} />;

  return (
    <ToastProvider>
      <Shell />
    </ToastProvider>
  );
};


