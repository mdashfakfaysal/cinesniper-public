import React, { useState } from "react";
import { Check, ChevronDown, X } from "lucide-react";
import type { BookingRecord } from "../types";
import { formatClock, formatStamp } from "../lib/format";

/** Canonical happy path of the backend booking FSM (booking/orchestrator.py). */
const HAPPY_PATH = [
  "WATCHING",
  "MOVIE_DISCOVERED",
  "SHOWTIME_AVAILABLE",
  "SHOWTIME_MATCHED",
  "SEATS_EVALUATED",
  "BOOKING_PREPARED",
  "SEATS_RESERVED",
  "AWAITING_AUTHORIZATION",
  "PAYMENT_PENDING",
  "CONFIRMATION_PENDING",
  "BOOKING_CONFIRMED",
];
/** Optional hop that is only shown when it actually happened (needs programmatic holds). */
const OPTIONAL = new Set(["SEATS_RESERVED"]);
const FAILURE = new Set(["FAILED_TERMINAL", "FAILED_RECOVERABLE", "CANCELLED", "EXPIRED"]);
export const TERMINAL = new Set(["BOOKING_CONFIRMED", "CANCELLED", "EXPIRED", "FAILED_TERMINAL"]);

const LABELS: Record<string, string> = {
  WATCHING: "Watching",
  MOVIE_DISCOVERED: "Movie found",
  SHOWTIME_AVAILABLE: "Show opened",
  SHOWTIME_MATCHED: "Show matched",
  SEATS_EVALUATED: "Seats ranked",
  BOOKING_PREPARED: "Booking prepared",
  SEATS_RESERVED: "Seats held",
  AWAITING_AUTHORIZATION: "Awaiting you",
  PAYMENT_PENDING: "Payment",
  CONFIRMATION_PENDING: "Confirming",
  BOOKING_CONFIRMED: "Confirmed",
  FAILED_RECOVERABLE: "Retryable failure",
  FAILED_TERMINAL: "Failed",
  CANCELLED: "Cancelled",
  EXPIRED: "Expired",
};
export const stateLabel = (s: string) => LABELS[s] ?? s.replace(/_/g, " ").toLowerCase();

interface Node {
  state: string;
  at?: string;
  note?: string;
  kind: "done" | "current" | "future";
}

function buildNodes(b: BookingRecord): Node[] {
  const visited: Node[] = [];
  const hist = b.state_history ?? [];
  if (hist.length) {
    visited.push({ state: hist[0].from, at: hist[0].at, kind: "done" });
    for (const h of hist) {
      if (visited[visited.length - 1]?.state === h.to) continue;
      visited.push({ state: h.to, at: h.at, note: h.note, kind: "done" });
    }
  } else {
    visited.push({ state: b.state, at: b.created_at, kind: "done" });
  }
  // Ensure the last node reflects the live state.
  if (visited[visited.length - 1].state !== b.state) visited.push({ state: b.state, at: b.updated_at, kind: "done" });
  visited[visited.length - 1].kind = "current";

  if (TERMINAL.has(b.state) || FAILURE.has(b.state)) return visited;
  const idx = HAPPY_PATH.indexOf(b.state);
  if (idx === -1) return visited;
  const future = HAPPY_PATH.slice(idx + 1)
    .filter((s) => !OPTIONAL.has(s))
    .map<Node>((s) => ({ state: s, kind: "future" }));
  return [...visited, ...future];
}

export const BookingTimeline: React.FC<{ booking: BookingRecord }> = ({ booking }) => {
  const [open, setOpen] = useState(false);
  const nodes = buildNodes(booking);
  const ok = booking.state === "BOOKING_CONFIRMED";
  const fail = FAILURE.has(booking.state);

  return (
    <div>
      <ol className="cs-timeline" aria-label="Booking state timeline">
        {nodes.map((n, i) => {
          const cls = [
            "cs-step",
            n.kind,
            n.kind === "current" && ok ? "ok" : "",
            n.kind === "current" && fail ? "fail" : "",
          ].join(" ");
          return (
            <li key={`${n.state}-${i}`} className={cls} title={n.note || undefined} aria-current={n.kind === "current" ? "step" : undefined}>
              <span className="cs-step-dot" aria-hidden="true">
                {n.kind === "done" && <Check size={11} strokeWidth={3.5} />}
                {n.kind === "current" && ok && <Check size={11} strokeWidth={3.5} />}
                {n.kind === "current" && fail && <X size={11} strokeWidth={3.5} />}
              </span>
              <div className="cs-step-name">{stateLabel(n.state)}</div>
              <div className="cs-step-time">{n.at ? formatClock(n.at) : n.kind === "future" ? "pending" : ""}</div>
            </li>
          );
        })}
      </ol>
      {booking.state_history?.length > 0 && (
        <>
          <button className="cs-disclosure" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            <ChevronDown size={13} style={{ transform: open ? "rotate(180deg)" : undefined, transition: "transform 200ms" }} />
            {open ? "Hide" : "Show"} state log ({booking.state_history.length} transitions · Asia/Dhaka)
          </button>
          {open && (
            <ul className="cs-log" style={{ marginTop: 8 }}>
              {booking.state_history.map((h, i) => (
                <li key={i}>
                  <time dateTime={h.at}>{formatStamp(h.at).split(", ").pop()}</time>
                  <span>
                    <code>{h.from}</code> → <code>{h.to}</code>
                    {h.note && <span className="cs-secondary"> — {h.note}</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
};
