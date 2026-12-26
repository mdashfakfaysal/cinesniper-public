import React, { useEffect, useMemo, useState } from "react";
import { Armchair, CalendarDays, Check, Clock, Film, Globe2, MapPin, Plus, Search, SlidersHorizontal } from "lucide-react";
import type { Movie, Showtime, Venue, WatchlistRecord } from "../types";
import { formatPaisa } from "../api/client";
import type { QuickWatchFn } from "../App";
import { Countdown, MovieCard, isWatched } from "../components/MovieCard";
import { Backdrop, Drawer, Poster } from "../components/ui";
import { PAGE_PATHS, linkHandler, navigate, seatsPath } from "../router";
import { daysUntil, formatLongDate, formatRuntime, formatShortDate, relativeDayLabel, titleCase } from "../lib/format";

interface Props {
  movies: Movie[];
  venues: Venue[];
  shows: Showtime[];
  watchlists: WatchlistRecord[];
  openMovieId: string | null;
  loaded: boolean;
  onQuickWatch: QuickWatchFn;
  onInspectSeats: (showId: string) => void;
}

type Tab = "now_showing" | "upcoming";

export const MovieExplorerPage: React.FC<Props> = ({ movies, venues, shows, watchlists, openMovieId, loaded, onQuickWatch, onInspectSeats }) => {
  const initialTab: Tab = new URLSearchParams(window.location.search).get("tab") === "upcoming" ? "upcoming" : "now_showing";
  const [tab, setTabState] = useState<Tab>(initialTab);
  const [search, setSearch] = useState("");
  const [branchFilter, setBranchFilter] = useState("");
  const [genre, setGenre] = useState("");

  const setTab = (t: Tab) => {
    setTabState(t);
    setGenre("");
    window.history.replaceState(null, "", `${window.location.pathname}${t === "upcoming" ? "?tab=upcoming" : ""}`);
  };

  const venuesById = useMemo(() => new Map(venues.map((v) => [v.id, v])), [venues]);
  const showsByMovie = useMemo(() => {
    const map = new Map<string, Showtime[]>();
    for (const s of shows) {
      if (branchFilter && s.venue_id !== branchFilter) continue;
      const list = map.get(s.movie_id) ?? [];
      list.push(s);
      map.set(s.movie_id, list);
    }
    for (const list of map.values()) list.sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time));
    return map;
  }, [shows, branchFilter]);

  const tabMovies = movies.filter((m) => (tab === "now_showing" ? m.is_now_showing : m.is_upcoming));
  const genres = useMemo(() => {
    const counts = new Map<string, number>();
    for (const m of tabMovies) for (const g of m.genres) counts.set(g.toLowerCase(), (counts.get(g.toLowerCase()) ?? 0) + 1);
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10).map(([g]) => g);
  }, [tabMovies]);

  const q = search.trim().toLowerCase();
  const filteredMovies = tabMovies
    .filter((m) => !q || m.title.toLowerCase().includes(q) || m.title_bn?.includes(search.trim()))
    .filter((m) => !genre || m.genres.some((g) => g.toLowerCase() === genre))
    .filter((m) => tab === "upcoming" || !branchFilter || (showsByMovie.get(m.id)?.length ?? 0) > 0)
    .sort((a, b) =>
      tab === "upcoming"
        ? (a.local_release_date ?? a.release_date ?? "9999").localeCompare(b.local_release_date ?? b.release_date ?? "9999")
        : (showsByMovie.get(b.id)?.length ?? 0) - (showsByMovie.get(a.id)?.length ?? 0)
    );

  const openMovie = openMovieId ? movies.find((m) => m.id === openMovieId) ?? null : null;
  const closeDrawer = () => navigate(`${PAGE_PATHS.movies}${tab === "upcoming" ? "?tab=upcoming" : ""}`);

  // Opening a deep-linked upcoming movie should land on the matching tab.
  useEffect(() => {
    if (openMovie && openMovie.is_upcoming && !openMovie.is_now_showing && tab !== "upcoming") setTabState("upcoming");
  }, [openMovie]);

  const nowCount = movies.filter((m) => m.is_now_showing).length;
  const upCount = movies.filter((m) => m.is_upcoming).length;
  const branchName = branchFilter ? venuesById.get(branchFilter)?.name : "";

  return (
    <div>
      <div className="cs-header">
        <div>
          <div className="cs-eyebrow">Live catalogue</div>
          <h1 className="cs-page-title">
            Movie <em>Explorer</em>
          </h1>
          <p className="cs-page-sub">Every film on STAR Cineplex right now and on the horizon, with real-time showtimes across {venues.length || 9} branches.</p>
        </div>
        <div className="cs-segment" role="group" aria-label="Catalogue">
          <button aria-pressed={tab === "now_showing"} onClick={() => setTab("now_showing")}>
            Now Showing <span className="cs-segment-count">{nowCount}</span>
          </button>
          <button aria-pressed={tab === "upcoming"} onClick={() => setTab("upcoming")}>
            Coming Soon <span className="cs-segment-count">{upCount}</span>
          </button>
        </div>
      </div>

      <div className="cs-card" style={{ marginBottom: "var(--cs-space-6)", padding: "var(--cs-space-4)" }}>
        <div className="cs-form-grid" style={{ gridTemplateColumns: "minmax(0,1.4fr) minmax(0,1fr)" }}>
          <div className="cs-input-icon">
            <Search size={15} />
            <input className="cs-input" aria-label="Search movies" placeholder="Search titles — Avengers, Dune, Shekor…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <select className="cs-select" aria-label="Filter by branch" value={branchFilter} onChange={(e) => setBranchFilter(e.target.value)}>
            <option value="">All branches ({venues.length})</option>
            {venues.map((v) => (
              <option key={v.id} value={v.id}>
                {v.short_code} · {v.name}
              </option>
            ))}
          </select>
        </div>
        {genres.length > 1 && (
          <div className="cs-chips" style={{ marginTop: "var(--cs-space-3)", alignItems: "center" }}>
            <SlidersHorizontal size={13} className="cs-muted" style={{ marginRight: 2 }} />
            <button className="cs-chip" aria-pressed={!genre} onClick={() => setGenre("")}>
              All genres
            </button>
            {genres.map((g) => (
              <button key={g} className="cs-chip" aria-pressed={genre === g} onClick={() => setGenre(genre === g ? "" : g)}>
                {titleCase(g)}
              </button>
            ))}
          </div>
        )}
      </div>

      {!loaded ? (
        <div className="cs-poster-grid" aria-busy="true">
          {Array.from({ length: 12 }, (_, i) => (
            <div key={i}>
              <div className="cs-skeleton" style={{ aspectRatio: "2/3", borderRadius: 12 }} />
              <div className="cs-skeleton" style={{ height: 12, marginTop: 12, width: "80%" }} />
            </div>
          ))}
        </div>
      ) : filteredMovies.length ? (
        <div className="cs-poster-grid">
          {filteredMovies.map((m, i) => {
            const ms = showsByMovie.get(m.id) ?? [];
            const watched = isWatched(m, watchlists);
            const minPrice = ms.reduce((acc, s) => (s.min_price_paisa > 0 ? Math.min(acc, s.min_price_paisa) : acc), Number.POSITIVE_INFINITY);
            const d = daysUntil(m.local_release_date ?? m.release_date);
            return (
              <MovieCard
                key={m.id}
                movie={m}
                eager={i < 6}
                corner={watched ? <span className="cs-badge cs-badge-ok"><Check size={11} /> Watching</span> : undefined}
                footer={
                  tab === "upcoming" ? (
                    <>
                      <Countdown days={d} />
                      {!watched && (
                        <button className="cs-btn cs-btn-sm" onClick={() => onQuickWatch(m, branchFilter || undefined)} aria-label={`Watch ${m.title}`}>
                          <Plus size={12} /> Watch
                        </button>
                      )}
                    </>
                  ) : (
                    <>
                      <span>
                        <strong className="cs-num">{ms.length}</strong> <span className="cs-muted">shows{branchFilter ? " here" : ""}</span>
                      </span>
                      <span className="cs-num">{Number.isFinite(minPrice) ? `from ${formatPaisa(minPrice)}` : ""}</span>
                    </>
                  )
                }
              />
            );
          })}
        </div>
      ) : (
        <div className="cs-card cs-empty">
          <Film size={26} />
          <div className="cs-empty-title">Nothing matches</div>
          <div>
            {tab === "now_showing" && branchFilter ? `No current films are scheduled at ${branchName}.` : "Try a different search or genre."}
          </div>
        </div>
      )}

      <MovieDrawer
        movie={openMovie}
        shows={openMovie ? showsByMovie.get(openMovie.id) ?? [] : []}
        venuesById={venuesById}
        branchName={branchName}
        watched={openMovie ? isWatched(openMovie, watchlists) : false}
        onClose={closeDrawer}
        onWatch={() => openMovie && onQuickWatch(openMovie, branchFilter || undefined)}
        onInspectSeats={onInspectSeats}
      />
    </div>
  );
};

const MovieDrawer: React.FC<{
  movie: Movie | null;
  shows: Showtime[];
  venuesById: Map<string, Venue>;
  branchName?: string;
  watched: boolean;
  onClose: () => void;
  onWatch: () => void;
  onInspectSeats: (showId: string) => void;
}> = ({ movie, shows, venuesById, branchName, watched, onClose, onWatch, onInspectSeats }) => {
  const [expanded, setExpanded] = useState(false);
  useEffect(() => setExpanded(false), [movie?.id]);

  const byDate = useMemo(() => {
    const days = new Map<string, Map<string, Showtime[]>>();
    for (const s of shows) {
      const day = days.get(s.date) ?? new Map<string, Showtime[]>();
      const list = day.get(s.venue_id) ?? [];
      list.push(s);
      day.set(s.venue_id, list);
      days.set(s.date, day);
    }
    return [...days.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [shows]);

  if (!movie) return null;
  const release = movie.local_release_date ?? movie.release_date;
  const d = daysUntil(release);
  const longSynopsis = (movie.synopsis ?? "").length > 360;

  return (
    <Drawer
      open={!!movie}
      onClose={onClose}
      eyebrow={movie.is_upcoming && !movie.is_now_showing ? "Coming soon" : "Now showing"}
      title={movie.title}
      footer={
        <>
          <a className="cs-btn cs-btn-ghost" href={`${PAGE_PATHS.watchlists}?new=${encodeURIComponent(movie.title)}`} onClick={linkHandler(`${PAGE_PATHS.watchlists}?new=${encodeURIComponent(movie.title)}`)}>
            Custom watchlist…
          </a>
          {watched ? (
            <span className="cs-badge cs-badge-ok" style={{ alignSelf: "center" }}>
              <Check size={12} /> On your watchlist
            </span>
          ) : (
            <button className="cs-btn cs-btn-primary" onClick={onWatch}>
              <Plus size={14} /> Quick watch
            </button>
          )}
        </>
      }
    >
      <div className="cs-movie-hero">
        <Backdrop src={movie.poster_url} />
        <Poster movie={movie} eager />
        <div style={{ alignSelf: "end" }}>
          {movie.title_bn && movie.title_bn !== movie.title && (
            <div style={{ fontSize: 15, color: "var(--cs-text-secondary)", marginBottom: 8 }} lang="bn">
              {movie.title_bn}
            </div>
          )}
          <div className="cs-chips" style={{ marginBottom: 12 }}>
            {movie.formats.map((f) => (
              <span key={f} className="cs-badge cs-badge-gold">
                {f}
              </span>
            ))}
            {movie.genres.map((g) => (
              <span key={g} className="cs-badge">
                {titleCase(g)}
              </span>
            ))}
          </div>
          <div className="cs-wl-facts" style={{ fontSize: 12.5 }}>
            <span>
              <Clock size={13} /> {formatRuntime(movie.duration_minutes)}
            </span>
            <span>
              <Globe2 size={13} /> {(movie.language || "—").toUpperCase()}
            </span>
            <span>
              <CalendarDays size={13} /> {release ? formatLongDate(release) : "Release TBA"}
              {d !== null && d > 0 ? ` · in ${d} day${d === 1 ? "" : "s"}` : ""}
            </span>
          </div>
        </div>
      </div>

      {movie.synopsis && (
        <>
          <p className={`cs-synopsis ${longSynopsis && !expanded ? "clamped" : ""}`} style={{ marginTop: 0 }}>
            {movie.synopsis}
          </p>
          {longSynopsis && (
            <button className="cs-disclosure" onClick={() => setExpanded((v) => !v)} style={{ marginBottom: 12 }}>
              {expanded ? "Show less" : "Read more"}
            </button>
          )}
        </>
      )}

      <div className="cs-section-head" style={{ marginTop: 24 }}>
        <h3 className="cs-section-title" style={{ fontSize: 22 }}>
          Showtimes{branchName ? ` · ${branchName}` : ""}
        </h3>
        <span className="cs-muted" style={{ fontSize: 12 }}>
          {shows.length} total
        </span>
      </div>

      {byDate.length ? (
        byDate.map(([date, byVenue]) => (
          <div className="cs-day-group" key={date}>
            <div className="cs-day-label">
              {relativeDayLabel(date)} <small>{formatShortDate(date)}</small>
            </div>
            {[...byVenue.entries()].map(([venueId, list]) => {
              const v = venuesById.get(venueId);
              return (
                <div className="cs-venue-line" key={venueId}>
                  <span className="cs-venue-code" title={v?.name}>
                    {v?.short_code ?? "—"}
                  </span>
                  <div className="cs-chips">
                    {list.map((s) => {
                      const low = s.total_seats > 0 && s.available_seats / s.total_seats < 0.15;
                      return (
                        <a
                          key={s.id}
                          className={`cs-showtime ${low ? "low" : ""}`}
                          href={seatsPath(s.id)}
                          onClick={(e) => {
                            if (e.button !== 0 || e.metaKey || e.ctrlKey) return;
                            e.preventDefault();
                            onInspectSeats(s.id);
                          }}
                          title={`${v?.name ?? ""} · ${s.available_seats}/${s.total_seats} seats free · open seat intelligence`}
                        >
                          <strong>{s.time}</strong>
                          <span>
                            {s.format} · {s.available_seats} free{s.min_price_paisa ? ` · ${formatPaisa(s.min_price_paisa)}` : ""}
                          </span>
                        </a>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        ))
      ) : (
        <div className="cs-empty" style={{ padding: "20px 0" }}>
          <Armchair size={22} />
          <div>{movie.is_upcoming ? "Not on sale yet — watch it to be alerted the moment tickets drop." : "No showtimes for the selected branch."}</div>
          {branchName && (
            <div className="cs-muted" style={{ fontSize: 12 }}>
              <MapPin size={12} style={{ verticalAlign: -2 }} /> Filtered to {branchName}
            </div>
          )}
        </div>
      )}
    </Drawer>
  );
};
