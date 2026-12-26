import { useCallback, useEffect, useState } from "react";
import type React from "react";

/**
 * Minimal History-API router (no dependency). FastAPI serves index.html for
 * every non-/api path, and Vite's dev server does the same, so deep links work.
 */
export type PageId = "overview" | "movies" | "watchlists" | "seats" | "bookings" | "analytics" | "settings";

export const PAGE_PATHS: Record<PageId, string> = {
  overview: "/",
  movies: "/movies",
  watchlists: "/watchlists",
  seats: "/seats",
  bookings: "/bookings",
  analytics: "/analytics",
  settings: "/settings",
};

export interface Route {
  page: PageId;
  /** `/seats/:showId` */
  showId: string | null;
  /** `/movies/:movieId` opens the movie detail drawer */
  movieId: string | null;
  search: URLSearchParams;
}

export function parseLocation(pathname: string, search: string): Route {
  const parts = pathname.replace(/\/+$/, "").split("/").filter(Boolean);
  const head = parts[0] ?? "";
  const params = new URLSearchParams(search);
  const base: Route = { page: "overview", showId: null, movieId: null, search: params };
  switch (head) {
    case "":
      return base;
    case "movies":
      return { ...base, page: "movies", movieId: parts[1] ? decodeURIComponent(parts[1]) : null };
    case "seats":
      return { ...base, page: "seats", showId: parts[1] ? decodeURIComponent(parts[1]) : null };
    case "watchlists":
    case "bookings":
    case "analytics":
    case "settings":
      return { ...base, page: head };
    default:
      return base;
  }
}

const prefix = import.meta.env.BASE_URL.replace(/\/$/, "");
const NAV_EVENT = "cs:navigate";

export function navigate(to: string, opts?: { replace?: boolean }) {
  to = prefix + to;
  const current = window.location.pathname + window.location.search;
  if (to === current) return;
  if (opts?.replace) window.history.replaceState(null, "", to);
  else window.history.pushState(null, "", to);
  window.dispatchEvent(new Event(NAV_EVENT));
}

export function useRoute(): Route {
  const read = useCallback(() => parseLocation(window.location.pathname.slice(prefix.length), window.location.search), []);
  const [route, setRoute] = useState<Route>(read);

  useEffect(() => {
    const onChange = () => {
      const next = read();
      setRoute((prev) => {
        // Only scroll to top when the page itself changes (not when a drawer opens).
        if (prev.page !== next.page) window.scrollTo({ top: 0 });
        return next;
      });
    };
    window.addEventListener("popstate", onChange);
    window.addEventListener(NAV_EVENT, onChange);
    return () => {
      window.removeEventListener("popstate", onChange);
      window.removeEventListener(NAV_EVENT, onChange);
    };
  }, [read]);

  return route;
}

/** onClick handler for <a href> that keeps ctrl/cmd/middle-click working natively. */
export function linkHandler(to: string) {
  return (e: React.MouseEvent<HTMLAnchorElement>) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navigate(to);
  };
}

export const seatsPath = (showId: string) => `${PAGE_PATHS.seats}/${encodeURIComponent(showId)}`;
export const moviePath = (movieId: string) => `${PAGE_PATHS.movies}/${encodeURIComponent(movieId)}`;

