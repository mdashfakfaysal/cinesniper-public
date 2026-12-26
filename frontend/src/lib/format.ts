/** Date/time helpers pinned to Asia/Dhaka, matching the backend's timezone rules. */
export const DHAKA_TZ = "Asia/Dhaka";

const ymdFmt = new Intl.DateTimeFormat("en-CA", { timeZone: DHAKA_TZ, year: "numeric", month: "2-digit", day: "2-digit" });

/** Today's calendar date in Dhaka as YYYY-MM-DD. */
export function todayDhaka(): string {
  return ymdFmt.format(new Date());
}

/** Tomorrow's calendar date in Dhaka as YYYY-MM-DD. */
export function tomorrowDhaka(): string {
  const next = new Date(ymdToUtcMs(todayDhaka()));
  next.setUTCDate(next.getUTCDate() + 1);
  return next.toISOString().slice(0, 10);
}

function ymdToUtcMs(ymd: string): number {
  const [y, m, d] = ymd.split("-").map(Number);
  return Date.UTC(y, (m || 1) - 1, d || 1);
}

/** Whole days from today (Dhaka) until the given YYYY-MM-DD. Negative if past. */
export function daysUntil(ymd: string | null | undefined): number | null {
  if (!ymd || !/^\d{4}-\d{2}-\d{2}/.test(ymd)) return null;
  return Math.round((ymdToUtcMs(ymd.slice(0, 10)) - ymdToUtcMs(todayDhaka())) / 86_400_000);
}

const shortDateFmt = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "numeric", month: "short" });
const longDateFmt = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });

/** "18 Dec" for a YYYY-MM-DD calendar date (no timezone shifting). */
export function formatShortDate(ymd: string | null | undefined): string {
  if (!ymd) return "TBA";
  return shortDateFmt.format(new Date(ymdToUtcMs(ymd.slice(0, 10))));
}

/** "Fri, 18 Dec" for a YYYY-MM-DD calendar date. */
export function formatLongDate(ymd: string): string {
  return longDateFmt.format(new Date(ymdToUtcMs(ymd.slice(0, 10))));
}

/** "Today", "Tomorrow" or "Fri, 18 Dec". */
export function relativeDayLabel(ymd: string): string {
  const d = daysUntil(ymd);
  if (d === 0) return "Today";
  if (d === 1) return "Tomorrow";
  return formatLongDate(ymd);
}

const stampFmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: DHAKA_TZ,
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});
const clockFmt = new Intl.DateTimeFormat("en-GB", { timeZone: DHAKA_TZ, hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });

/** Format an ISO timestamp (UTC from the backend) in Dhaka local time. */
export function formatStamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso).slice(0, 19) : stampFmt.format(d);
}

export function formatClock(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : clockFmt.format(d);
}

/** "2h 14m" from seconds. */
export function formatDuration(totalSeconds: number | null | undefined): string {
  const s = Math.max(0, Math.floor(totalSeconds ?? 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s % 60}s`;
  return `${s}s`;
}

export function formatRuntime(minutes: number | null | undefined): string {
  if (!minutes) return "Runtime TBA";
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return h ? `${h}h ${String(m).padStart(2, "0")}m` : `${m}m`;
}

/** "18:45" → "6:45 PM" style is avoided on purpose: Dhaka cinemas print 24h times. */
export function titleCase(s: string): string {
  return s.replace(/[-_]/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export const splitCsv = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
