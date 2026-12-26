import React from "react";
import type { Movie, WatchlistRecord } from "../types";
import { linkHandler, moviePath } from "../router";
import { Poster } from "./ui";

export function isWatched(movie: Movie, watchlists: WatchlistRecord[]): boolean {
  const t = movie.title.trim().toLowerCase();
  return watchlists.some(
    (w) => w.status !== "expired" && (w.matched_movie_id === movie.id || w.movie_title.trim().toLowerCase() === t)
  );
}

export const MovieCard: React.FC<{
  movie: Movie;
  corner?: React.ReactNode;
  footer?: React.ReactNode;
  eager?: boolean;
}> = ({ movie, corner, footer, eager }) => {
  const genres = movie.genres.slice(0, 2).join(" · ");
  return (
    <div className="cs-movie-card">
      <a className="cs-movie-link" href={moviePath(movie.id)} onClick={linkHandler(moviePath(movie.id))}>
        <Poster movie={movie} eager={eager}>
          {movie.formats.length > 0 && (
            <div className="cs-poster-overlay" aria-hidden="true">
              {movie.formats.slice(0, 3).map((f) => (
                <span key={f} className={`cs-poster-tag ${/3d|imax|4dx/i.test(f) ? "gold" : ""}`}>
                  {f}
                </span>
              ))}
            </div>
          )}
          {corner && <div className="cs-poster-corner">{corner}</div>}
        </Poster>
        <div>
          <div className="cs-movie-title">{movie.title}</div>
          <div className="cs-movie-meta">
            {genres || "Feature"}
            {movie.language ? ` · ${movie.language.toUpperCase()}` : ""}
          </div>
        </div>
      </a>
      {footer && <div className="cs-movie-foot">{footer}</div>}
    </div>
  );
};

/** Release countdown for upcoming films. A past date on a still-upcoming film means the local release slipped. */
export const Countdown: React.FC<{ days: number | null }> = ({ days }) => {
  if (days === null) return <span className="cs-countdown" style={{ fontSize: 16 }}>TBA</span>;
  if (days <= 0)
    return (
      <span className="cs-countdown" style={{ fontSize: 16 }} title="Listed release date has passed — tickets could drop any day">
        Any day
      </span>
    );
  return (
    <span className="cs-countdown">
      {days}
      <small>{days === 1 ? "day" : "days"}</small>
    </span>
  );
};
