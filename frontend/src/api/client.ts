import type {
  BookingRecord,
  HealthResponse,
  Movie,
  SeatEvaluation,
  SeatPreferences,
  Showtime,
  Venue,
  WatchlistRecord,
} from "../types";

const API_TOKEN_KEY = "cinesniper_api_token";
const DASHBOARD_LOCK_EVENT = "cs:dashboard-lock";
let lockVersion = 0;

const readToken = () => localStorage.getItem(API_TOKEN_KEY) || "";

export const hasDashboardToken = () => Boolean(readToken());

export function lockDashboard() {
  localStorage.removeItem(API_TOKEN_KEY);
  lockVersion += 1;
  window.dispatchEvent(new Event(DASHBOARD_LOCK_EVENT));
}

export function subscribeToDashboardLock(onLock: () => void) {
  const onStorage = (event: StorageEvent) => {
    if (event.storageArea === localStorage && event.key === API_TOKEN_KEY && !readToken()) {
      lockVersion += 1;
      onLock();
    }
  };
  window.addEventListener(DASHBOARD_LOCK_EVENT, onLock);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(DASHBOARD_LOCK_EVENT, onLock);
    window.removeEventListener("storage", onStorage);
  };
}

export class ApiAuthError extends Error {
  constructor() {
    super("The API token was missing or rejected.");
  }
}

async function req<T>(path: string, init?: RequestInit, candidateToken?: string): Promise<T> {
  if (import.meta.env.MODE === "demo") return (await import("./demo")).simulate(path, init) as T;
  const token = candidateToken ?? readToken();
  const requestVersion = lockVersion;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
  const res = await fetch(path, { ...init, headers, cache: "no-store" });
  if (res.status === 401 || res.status === 403) {
    if (candidateToken === undefined && requestVersion === lockVersion && token === readToken()) {
      lockDashboard();
    }
    throw new ApiAuthError();
  }
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export async function unlockDashboard(token: string) {
  await req<Record<string, unknown>>("/api/settings", undefined, token);
  localStorage.setItem(API_TOKEN_KEY, token);
}

export const api = {
  getHealth: () => req<HealthResponse>("/api/health"),
  startMonitor: () => req<{ running: boolean }>("/api/monitor/start", { method: "POST" }),
  stopMonitor: () => req<{ running: boolean }>("/api/monitor/stop", { method: "POST" }),
  pollNow: () => req<Record<string, unknown>>("/api/monitor/poll", { method: "POST" }),
  emergencyStop: () => req<Record<string, unknown>>("/api/emergency-stop", { method: "POST" }),
  clearEmergencyStop: () => req<Record<string, unknown>>("/api/emergency-stop/clear", { method: "POST" }),

  getVenues: () => req<Venue[]>("/api/venues"),
  getMovies: (params?: { status?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.q) qs.set("q", params.q);
    return req<Movie[]>(`/api/movies${qs.toString() ? `?${qs}` : ""}`);
  },
  getShows: (params?: { movie_id?: string; venue_id?: string; date?: string }) => {
    const qs = new URLSearchParams();
    if (params?.movie_id) qs.set("movie_id", params.movie_id);
    if (params?.venue_id) qs.set("venue_id", params.venue_id);
    if (params?.date) qs.set("date", params.date);
    return req<Showtime[]>(`/api/shows${qs.toString() ? `?${qs}` : ""}`);
  },

  getWatchlists: () => req<WatchlistRecord[]>("/api/watchlists"),
  createWatchlist: (payload: Record<string, unknown>) =>
    req<WatchlistRecord>("/api/watchlists", { method: "POST", body: JSON.stringify(payload) }),
  updateWatchlist: (id: string, payload: Record<string, unknown>) =>
    req<WatchlistRecord>(`/api/watchlists/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteWatchlist: (id: string) =>
    req<{ deleted: boolean }>(`/api/watchlists/${id}`, { method: "DELETE" }),

  getShowSeats: (
    showId: string,
    opts?: { ticket_count?: number; max_budget_bdt?: number; category?: string; require_adjacent?: boolean }
  ) => {
    const qs = new URLSearchParams();
    if (opts?.ticket_count) qs.set("ticket_count", String(opts.ticket_count));
    if (opts?.max_budget_bdt) qs.set("max_budget_bdt", String(opts.max_budget_bdt));
    if (opts?.category) qs.set("category", opts.category);
    if (opts?.require_adjacent !== undefined) qs.set("require_adjacent", String(opts.require_adjacent));
    return req<SeatEvaluation>(`/api/shows/${showId}/seats${qs.toString() ? `?${qs}` : ""}`);
  },
  evaluateSeats: (show_id: string, preferences: SeatPreferences) =>
    req<SeatEvaluation>("/api/seats/evaluate", { method: "POST", body: JSON.stringify({ show_id, preferences }) }),

  getBookings: () => req<BookingRecord[]>("/api/bookings"),
  cancelBooking: (id: string) => req<BookingRecord>(`/api/bookings/${id}/cancel`, { method: "POST" }),
  confirmBooking: (id: string, provider_reference: string) =>
    req<BookingRecord>(`/api/bookings/${id}/confirm`, {
      method: "POST",
      body: JSON.stringify({ provider_reference }),
    }),

  getAnalytics: () => req<Record<string, unknown>>("/api/analytics"),
  getSettings: () => req<Record<string, unknown>>("/api/settings"),
  patchSettings: (payload: Record<string, unknown>) =>
    req<Record<string, unknown>>("/api/settings", { method: "PATCH", body: JSON.stringify(payload) }),
  injectDryRunRelease: (payload: Record<string, unknown>) =>
    req<Record<string, unknown>>("/api/dry-run/inject-release", { method: "POST", body: JSON.stringify(payload) }),
};

export function formatPaisa(paisa: number): string {
  const whole = Math.floor(paisa / 100);
  const rem = paisa % 100;
  return rem === 0 ? `৳${whole.toLocaleString()}` : `৳${whole.toLocaleString()}.${String(rem).padStart(2, "0")}`;
}

