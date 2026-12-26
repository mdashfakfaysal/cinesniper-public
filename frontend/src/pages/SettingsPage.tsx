import React, { useEffect, useState } from "react";
import { Bot, FlaskConical, Gauge, KeyRound, Lock, Radio, Save, ShieldAlert, Wallet } from "lucide-react";
import { api } from "../api/client";
import { SimTag, errorText, useToast } from "../components/ui";
import { todayDhaka, tomorrowDhaka } from "../lib/format";

const SIMULATED_OPENING_DATE = "2026-12-18";

interface Props {
  onRefresh: () => Promise<void> | void;
  onLock?: () => void;
}

export const SettingsPage: React.FC<Props> = ({ onRefresh, onLock }) => {
  const toast = useToast();
  const [cfg, setCfg] = useState<Record<string, any> | null>(null);
  const [pollSec, setPollSec] = useState(60);
  const [releaseSec, setReleaseSec] = useState(20);
  const [dailyCap, setDailyCap] = useState(5000);
  const [maxTickets, setMaxTickets] = useState(6);
  const [provider, setProvider] = useState("live");
  const [tgToken, setTgToken] = useState("");
  const [tgUsers, setTgUsers] = useState("");
  const [saving, setSaving] = useState(false);

  const load = async () => {
    const s = (await api.getSettings()) as Record<string, any>;
    setCfg(s);
    setPollSec(Number(s.poll_interval_seconds ?? 60));
    setReleaseSec(Number(s.release_poll_interval_seconds ?? 20));
    setDailyCap(Number(s.daily_spend_limit_bdt ?? 5000));
    setMaxTickets(Number(s.max_tickets_per_booking ?? 6));
    setProvider(String(s.provider ?? "live"));
    setTgUsers(Array.isArray(s.telegram_allowed_user_ids) ? s.telegram_allowed_user_ids.join(",") : "");
  };

  useEffect(() => {
    void load().catch((e) => toast(errorText(e), "error"));
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.patchSettings({
        poll_interval_seconds: pollSec,
        release_poll_interval_seconds: releaseSec,
        daily_spend_limit_bdt: dailyCap,
        max_tickets_per_booking: maxTickets,
        provider,
        ...(tgToken.trim() ? { telegram_bot_token: tgToken.trim() } : {}),
        telegram_allowed_user_ids: tgUsers,
      });
      setTgToken("");
      toast("Settings saved securely.");
      await load();
      await onRefresh();
    } catch (err) {
      toast(errorText(err), "error");
    } finally {
      setSaving(false);
    }
  };

  const simulateDrop = async () => {
    try {
      const date = SIMULATED_OPENING_DATE > todayDhaka() ? SIMULATED_OPENING_DATE : tomorrowDhaka();
      const res = await api.injectDryRunRelease({
        movie_id: "sim-movie-doomsday",
        venue_id: "ec41bb92-83ea-4eeb-939f-67b1c6ab51bd",
        date,
        time: "20:15",
        format: "2D",
      });
      toast(`[SIMULATED] Injected release ${String(res.injected_show_id)}. Check the Booking Center.`);
      await onRefresh();
    } catch (err) {
      toast(errorText(err), "error");
    }
  };

  const savedProvider = String(cfg?.provider ?? "live");
  const dirtyProvider = provider !== savedProvider;

  return (
    <div>
      <div className="cs-header">
        <div>
          <div className="cs-eyebrow">Safety controls</div>
          <h1 className="cs-page-title">
            Settings & <em>guardrails</em>
          </h1>
          <p className="cs-page-sub">Provider mode, spending limits, respectful polling bounds and Telegram authorization. Secrets are write-only and never displayed.</p>
        </div>
        {onLock && (
          <button className="cs-btn" type="button" onClick={onLock}>
            <Lock size={14} /> Lock
          </button>
        )}
      </div>

      <form onSubmit={save}>
        <div className="cs-card" style={{ marginBottom: "var(--cs-space-4)" }}>
          <h2 className="cs-card-title">
            <span>
              <Radio size={15} color="var(--cs-accent-gold)" /> Provider adapter
            </span>
            {dirtyProvider && <span className="cs-badge cs-badge-warn">Unsaved</span>}
          </h2>
          <div className="cs-provider-grid" role="radiogroup" aria-label="Provider adapter">
            <button type="button" role="radio" aria-checked={provider === "live"} aria-pressed={provider === "live"} className="cs-provider-card" onClick={() => setProvider("live")}>
              <span className={`cs-pulse ${provider === "live" ? "ok" : ""}`} style={{ marginTop: 6 }} />
              <span>
                <strong>STAR Cineplex Bangladesh — Live</strong>
                <span>Public catalogue, live seat maps and official checkout deep links. Read-only; no purchases.</span>
              </span>
            </button>
            <button type="button" role="radio" aria-checked={provider === "dry_run"} aria-pressed={provider === "dry_run"} className="cs-provider-card sim" onClick={() => setProvider("dry_run")}>
              <FlaskConical size={18} color="var(--cs-sim-fg)" style={{ flex: "none", marginTop: 2 }} />
              <span>
                <strong style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  Dry-Run fixtures <SimTag />
                </strong>
                <span>Deterministic local data to rehearse the full pipeline. Every record is labelled [SIMULATED].</span>
              </span>
            </button>
          </div>
          {savedProvider === "dry_run" && (
            <div className="cs-row-actions" style={{ marginTop: 14 }}>
              <button className="cs-btn" type="button" onClick={simulateDrop}>
                <FlaskConical size={14} /> Inject simulated ticket drop
              </button>
              <span className="cs-muted" style={{ fontSize: 12 }}>
                Creates a [SIMULATED] release and runs an immediate detection cycle.
              </span>
            </div>
          )}
        </div>

        <div className="cs-grid-2" style={{ alignItems: "start" }}>
          <div className="cs-card">
            <h2 className="cs-card-title">
              <span>
                <Wallet size={15} color="var(--cs-accent-gold)" /> Financial guardrails
              </span>
            </h2>
            <div className="cs-form-grid">
              <div className="cs-field">
                <label htmlFor="s-cap">Daily spending cap (৳ BDT)</label>
                <input id="s-cap" className="cs-input cs-num" type="number" min={0} max={100000} value={dailyCap} onChange={(e) => setDailyCap(Number(e.target.value))} />
                <div className="cs-field-hint">Enforced per Asia/Dhaka calendar day.</div>
              </div>
              <div className="cs-field">
                <label htmlFor="s-max">Max tickets per booking</label>
                <input id="s-max" className="cs-input cs-num" type="number" min={1} max={10} value={maxTickets} onChange={(e) => setMaxTickets(Number(e.target.value))} />
                <div className="cs-field-hint">1–10 seats.</div>
              </div>
            </div>
            <h2 className="cs-card-title" style={{ marginTop: 24 }}>
              <span>
                <Gauge size={15} color="var(--cs-accent-gold)" /> Respectful polling
              </span>
            </h2>
            <div className="cs-form-grid">
              <div className="cs-field">
                <label htmlFor="s-poll">Normal interval (s)</label>
                <input id="s-poll" className="cs-input cs-num" type="number" min={15} max={3600} value={pollSec} onChange={(e) => setPollSec(Number(e.target.value))} />
                <div className="cs-field-hint">Minimum 15 seconds.</div>
              </div>
              <div className="cs-field">
                <label htmlFor="s-rel">Near-release interval (s)</label>
                <input id="s-rel" className="cs-input cs-num" type="number" min={15} max={600} value={releaseSec} onChange={(e) => setReleaseSec(Number(e.target.value))} />
                <div className="cs-field-hint">Used close to expected ticket drops.</div>
              </div>
            </div>
          </div>

          <div className="cs-card">
            <h2 className="cs-card-title">
              <span>
                <Bot size={15} color="var(--cs-accent-gold)" /> Telegram control center
              </span>
              <span className={`cs-badge ${cfg?.telegram_configured ? "cs-badge-ok" : ""}`}>{cfg?.telegram_configured ? "Configured" : "Not configured"}</span>
            </h2>
            <div className="cs-form-grid" style={{ gridTemplateColumns: "1fr" }}>
              <div className="cs-field">
                <label htmlFor="s-tg-users">Authorized Telegram user IDs</label>
                <input id="s-tg-users" className="cs-input cs-mono" value={tgUsers} onChange={(e) => setTgUsers(e.target.value)} placeholder="123456789, 987654321" />
                <div className="cs-field-hint">Comma separated. Messages from any other account are ignored.</div>
              </div>
              <div className="cs-field">
                <label htmlFor="s-tg-token">
                  <KeyRound size={12} style={{ verticalAlign: -2, marginRight: 4 }} />
                  Bot token
                </label>
                <input
                  id="s-tg-token"
                  className="cs-input"
                  type="password"
                  autoComplete="off"
                  value={tgToken}
                  onChange={(e) => setTgToken(e.target.value)}
                  placeholder={cfg?.telegram_configured ? "•••••••• (configured — leave blank to keep)" : "Paste @BotFather token"}
                />
                <div className="cs-field-hint">Stored in the OS credential manager. Write-only: it is never sent back to this dashboard.</div>
              </div>
            </div>
          </div>
        </div>

        {cfg?.capabilities?.unattended_blocker_reason && (
          <div className="cs-card" style={{ marginBottom: "var(--cs-space-5)" }}>
            <h2 className="cs-card-title">
              <span>
                <ShieldAlert size={15} color="var(--cs-status-warn)" /> Provider compliance & Mode C status
              </span>
            </h2>
            <p style={{ margin: 0 }} className="cs-secondary">
              {cfg.capabilities.unattended_blocker_reason}
            </p>
          </div>
        )}

        <div className="cs-row-actions" style={{ position: "sticky", bottom: 16, justifyContent: "flex-end" }}>
          <button className="cs-btn cs-btn-primary" type="submit" disabled={saving} style={{ padding: "10px 18px" }}>
            <Save size={14} /> {saving ? "Saving…" : "Save settings"}
          </button>
        </div>
      </form>
    </div>
  );
};
