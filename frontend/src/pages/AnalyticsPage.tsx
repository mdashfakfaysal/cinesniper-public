import React, { useEffect, useState } from "react";
import { Bell, Cpu, Gauge, Radio, ShieldCheck } from "lucide-react";
import type { HealthResponse } from "../types";
import { api } from "../api/client";
import { formatDuration, formatStamp } from "../lib/format";

/* The analytics payload is loosely typed on the backend; read defensively. */
type AnyRec = Record<string, any>;

export const AnalyticsPage: React.FC<{ health: HealthResponse | null }> = ({ health }) => {
  const [data, setData] = useState<AnyRec | null>(null);

  useEffect(() => {
    const load = () => void api.getAnalytics().then(setData).catch(() => undefined);
    load();
    const t = window.setInterval(load, 15000);
    return () => window.clearInterval(t);
  }, []);

  const mon = data?.monitor ?? health?.monitor;
  const res = data?.resources;
  const summary = data?.summary;
  const poll = summary?.latencies?.poll_cycle;
  const errorRate = mon?.total_requests ? (100 * (mon.total_errors ?? 0)) / mon.total_requests : 0;
  const notifications: AnyRec[] = data?.notifications ?? [];
  const audits: AnyRec[] = data?.audit_logs ?? [];
  const outcomes: Record<string, number> = summary?.booking_outcomes ?? {};

  return (
    <div>
      <div className="cs-header">
        <div>
          <div className="cs-eyebrow">Telemetry</div>
          <h1 className="cs-page-title">
            Analytics & <em>audit</em>
          </h1>
          <p className="cs-page-sub">Real measured detection latency, request volume, process footprint and the full security audit trail.</p>
        </div>
      </div>

      <div className="cs-grid-4">
        <div className="cs-card cs-kpi">
          <div className="cs-kpi-label">
            <Radio size={13} /> Monitoring uptime
          </div>
          <div className="cs-kpi-value">{formatDuration(mon?.uptime_seconds)}</div>
          <div className="cs-kpi-meta">{mon?.total_polls ?? 0} polls · {mon?.total_detections ?? 0} detections</div>
        </div>
        <div className="cs-card cs-kpi">
          <div className="cs-kpi-label">
            <ShieldCheck size={13} /> Provider requests
          </div>
          <div className="cs-kpi-value">{mon?.total_requests ?? 0}</div>
          <div className="cs-kpi-meta">
            {mon?.total_errors ?? 0} errors · {errorRate.toFixed(1)}% · circuit {mon?.circuit_breaker?.state ?? "—"}
          </div>
        </div>
        <div className="cs-card cs-kpi">
          <div className="cs-kpi-label">
            <Gauge size={13} /> Poll processing
          </div>
          <div className="cs-kpi-value">
            {poll?.avg_ms ?? 0}
            <small>ms avg</small>
          </div>
          <div className="cs-kpi-meta">
            min {poll?.min_ms ?? 0} · max {poll?.max_ms ?? 0} ms · provider {mon?.last_provider_latency_ms ?? "—"} ms
          </div>
        </div>
        <div className="cs-card cs-kpi">
          <div className="cs-kpi-label">
            <Cpu size={13} /> Process footprint
          </div>
          <div className="cs-kpi-value">
            {res?.memory_rss_mb ?? health?.memory_mb ?? 0}
            <small>MB</small>
          </div>
          <div className="cs-kpi-meta">
            CPU {res?.cpu_percent ?? health?.cpu_percent ?? 0}% · {res?.threads ?? "—"} threads
          </div>
        </div>
      </div>

      {Object.keys(outcomes).length > 0 && (
        <div className="cs-card" style={{ marginBottom: "var(--cs-space-5)" }}>
          <h2 className="cs-card-title">Booking outcomes</h2>
          <div className="cs-chips">
            {Object.entries(outcomes).map(([k, v]) => (
              <span key={k} className="cs-badge">
                {k.replace(/_/g, " ").toLowerCase()} <strong className="cs-num" style={{ color: "var(--cs-text-primary)" }}>{String(v)}</strong>
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="cs-grid-2">
        <div className="cs-card">
          <h2 className="cs-card-title">
            <span>
              <Bell size={15} color="var(--cs-accent-gold)" /> Recent notifications
            </span>
            <span className="cs-badge">{notifications.length}</span>
          </h2>
          <div className="cs-table-wrap">
            <table className="cs-table">
              <thead>
                <tr>
                  <th>Channel</th>
                  <th>Summary</th>
                  <th>Sent (Dhaka)</th>
                </tr>
              </thead>
              <tbody>
                {notifications.map((n) => (
                  <tr key={n.dedup_key}>
                    <td>
                      <span className="cs-badge">{n.channel}</span>
                    </td>
                    <td>{n.summary}</td>
                    <td className="cs-num cs-muted" style={{ fontSize: 11.5, whiteSpace: "nowrap" }}>
                      {formatStamp(n.sent_at)}
                    </td>
                  </tr>
                ))}
                {!notifications.length && (
                  <tr>
                    <td colSpan={3} className="cs-secondary">
                      No notifications dispatched yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="cs-card">
          <h2 className="cs-card-title">
            <span>
              <ShieldCheck size={15} color="var(--cs-accent-gold)" /> Security & action audit log
            </span>
            <span className="cs-badge">{audits.length}</span>
          </h2>
          <div className="cs-table-wrap">
            <table className="cs-table">
              <thead>
                <tr>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>When (Dhaka)</th>
                </tr>
              </thead>
              <tbody>
                {audits.map((a) => (
                  <tr key={a.id}>
                    <td>{a.actor}</td>
                    <td>
                      <code>{a.action}</code>
                    </td>
                    <td className="cs-num cs-muted" style={{ fontSize: 11.5, whiteSpace: "nowrap" }}>
                      {formatStamp(a.created_at)}
                    </td>
                  </tr>
                ))}
                {!audits.length && (
                  <tr>
                    <td colSpan={3} className="cs-secondary">
                      No audit events yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
