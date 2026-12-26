import React, { useEffect, useMemo, useState } from "react";
import { Armchair, BookmarkPlus, Clock, MapPin, Pause, Pencil, Play, Plus, Trash2, Wallet } from "lucide-react";
import type { Movie, Venue, WatchlistRecord, WatchlistStatus } from "../types";
import { api } from "../api/client";
import { Drawer, Poster, errorText, useToast } from "../components/ui";
import { WatchlistForm, defaultDraft, matchesVenue, diffPayload, draftFromRecord, draftToPayload, type WatchlistDraft } from "../components/WatchlistForm";
import { daysUntil, formatShortDate } from "../lib/format";

interface Props {
  watchlists: WatchlistRecord[];
  venues: Venue[];
  movies: Movie[];
  onRefresh: () => Promise<void> | void;
  prefillTitle: string | null;
}

type EditorState = { mode: "create"; draft: WatchlistDraft } | { mode: "edit"; record: WatchlistRecord; draft: WatchlistDraft } | null;

const MODE_LABEL: Record<string, string> = {
  instant_alert: "A · Instant alert",
  assisted_booking: "B · Assisted",
  auto_purchase: "C · Auto-purchase",
};

export const WatchlistManagerPage: React.FC<Props> = ({ watchlists, venues, movies, onRefresh, prefillTitle }) => {
  const toast = useToast();
  const [editor, setEditor] = useState<EditorState>(null);
  const [saving, setSaving] = useState(false);
  const [filter, setFilter] = useState<"all" | WatchlistStatus>("all");
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

  const moviesById = useMemo(() => new Map(movies.map((m) => [m.id, m])), [movies]);
  const moviesByTitle = useMemo(() => new Map(movies.map((m) => [m.title.trim().toLowerCase(), m])), [movies]);
  const movieFor = (w: WatchlistRecord) => (w.matched_movie_id && moviesById.get(w.matched_movie_id)) || moviesByTitle.get(w.movie_title.trim().toLowerCase()) || null;
  const venueLabel = (token: string) => {
    const v = venues.find((x) => matchesVenue(token, x));
    return v ? v.short_code : token;
  };

  // `/watchlists?new=Title` opens the create drawer prefilled.
  useEffect(() => {
    if (prefillTitle !== null) {
      setEditor({ mode: "create", draft: defaultDraft(venues, prefillTitle) });
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, [prefillTitle]);

  const openCreate = (title = "") => setEditor({ mode: "create", draft: defaultDraft(venues, title) });
  const openEdit = (w: WatchlistRecord) => setEditor({ mode: "edit", record: w, draft: draftFromRecord(w) });
  const close = () => setEditor(null);

  const pendingPatch = editor?.mode === "edit" ? diffPayload(editor.record, editor.draft) : null;
  const changeCount = pendingPatch ? Object.keys(pendingPatch).length : 0;

  const save = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!editor || !editor.draft.movie_title.trim()) return;
    setSaving(true);
    try {
      if (editor.mode === "create") {
        await api.createWatchlist(draftToPayload(editor.draft));
        toast(`Now watching “${editor.draft.movie_title.trim()}”.`);
      } else {
        if (!changeCount) return close();
        await api.updateWatchlist(editor.record.id, pendingPatch!);
        toast(`Updated ${changeCount} field${changeCount === 1 ? "" : "s"} on “${editor.draft.movie_title.trim()}”.`);
      }
      close();
      await onRefresh();
    } catch (err) {
      toast(errorText(err), "error");
    } finally {
      setSaving(false);
    }
  };

  const togglePause = async (w: WatchlistRecord) => {
    try {
      await api.updateWatchlist(w.id, { status: w.status === "active" ? "paused" : "active" });
      await onRefresh();
    } catch (err) {
      toast(errorText(err), "error");
    }
  };

  const remove = async (w: WatchlistRecord) => {
    if (confirmDelete !== w.id) {
      setConfirmDelete(w.id);
      window.setTimeout(() => setConfirmDelete((c) => (c === w.id ? null : c)), 3500);
      return;
    }
    try {
      await api.deleteWatchlist(w.id);
      toast(`Deleted “${w.movie_title}”.`);
      setConfirmDelete(null);
      await onRefresh();
    } catch (err) {
      toast(errorText(err), "error");
    }
  };

  const counts = {
    all: watchlists.length,
    active: watchlists.filter((w) => w.status === "active").length,
    paused: watchlists.filter((w) => w.status === "paused").length,
  };
  const visible = filter === "all" ? watchlists : watchlists.filter((w) => w.status === filter);
  const suggestions = movies
    .filter((m) => m.is_upcoming && !watchlists.some((w) => w.movie_title.toLowerCase() === m.title.toLowerCase()))
    .sort((a, b) => (a.local_release_date ?? "9999").localeCompare(b.local_release_date ?? "9999"))
    .slice(0, 6);

  return (
    <div>
      <div className="cs-header">
        <div>
          <div className="cs-eyebrow">Release radar</div>
          <h1 className="cs-page-title">
            Your <em>watchlists</em>
          </h1>
          <p className="cs-page-sub">Set targets weeks ahead. One shared monitor checks every active watchlist on each poll and prepares seats the moment a show opens.</p>
        </div>
        <div className="cs-row-actions">
          {watchlists.length > 0 && (
            <div className="cs-segment" role="group" aria-label="Filter watchlists">
              {(["all", "active", "paused"] as const).map((f) => (
                <button key={f} aria-pressed={filter === f} onClick={() => setFilter(f)}>
                  {f[0].toUpperCase() + f.slice(1)} <span className="cs-segment-count">{counts[f]}</span>
                </button>
              ))}
            </div>
          )}
          <button className="cs-btn cs-btn-primary" onClick={() => openCreate()}>
            <Plus size={14} /> New watchlist
          </button>
        </div>
      </div>

      {watchlists.length === 0 ? (
        <div className="cs-card cs-empty" style={{ padding: "48px 24px" }}>
          <BookmarkPlus size={30} />
          <div className="cs-empty-title" style={{ fontSize: 26 }}>
            Nothing on the radar yet
          </div>
          <div style={{ maxWidth: 460 }}>Pick an upcoming release below or create a custom watchlist with branch, showtime, seat and budget rules.</div>
          <button className="cs-btn cs-btn-primary" style={{ marginTop: 12 }} onClick={() => openCreate()}>
            <Plus size={14} /> Create watchlist
          </button>
          {suggestions.length > 0 && (
            <div className="cs-suggest">
              {suggestions.map((m) => {
                const d = daysUntil(m.local_release_date ?? m.release_date);
                return (
                  <button key={m.id} className="cs-movie-card cs-movie-link" style={{ border: 0, background: "none", padding: 0, cursor: "pointer", textAlign: "left" }} onClick={() => openCreate(m.title)}>
                    <Poster movie={m} />
                    <span>
                      <span className="cs-movie-title" style={{ fontSize: 13 }}>
                        {m.title}
                      </span>
                      <span className="cs-movie-meta" style={{ display: "block" }}>
                        {d !== null && d > 0 ? `in ${d} days` : formatShortDate(m.local_release_date)}
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        <div className="cs-stack">
          {visible.map((w) => {
            const movie = movieFor(w);
            return (
              <article key={w.id} className={`cs-wl-card ${w.status !== "active" ? "paused" : ""}`}>
                <Poster movie={movie} title={w.movie_title} />
                <div style={{ minWidth: 0 }}>
                  <div className="cs-wl-title">
                    {w.movie_title}
                    <span className={`cs-badge ${w.status === "active" ? "cs-badge-ok" : w.status === "paused" ? "cs-badge-warn" : ""}`}>{w.status}</span>
                    <span className="cs-badge cs-badge-gold">{MODE_LABEL[w.booking_mode] ?? w.booking_mode}</span>
                  </div>
                  {w.matched_movie_title ? (
                    <div className="cs-confidence" style={{ marginTop: 4 }}>
                      <span className="cs-confidence-bar">
                        <i style={{ width: `${Math.round(w.match_confidence * 100)}%` }} />
                      </span>
                      Matched “{w.matched_movie_title}” · {Math.round(w.match_confidence * 100)}%
                    </div>
                  ) : (
                    <div className="cs-muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                      Not in catalogue yet — matching on every poll
                    </div>
                  )}
                  <div className="cs-wl-facts">
                    <span>
                      <MapPin size={12} /> {w.preferred_branches.map(venueLabel).join(", ") || "Any branch"}
                    </span>
                    <span>
                      <Clock size={12} /> {w.opening_day_only ? "Opening day" : w.preferred_dates.join(", ") || "Any date"} · {w.preferred_showtimes.join(", ") || "any time"}
                    </span>
                    <span>
                      <Armchair size={12} /> {w.ticket_count}× {w.preferred_seat_category || "any tier"}
                      {w.require_adjacent ? " · together" : ""}
                      {w.prohibited_rows.length ? ` · avoid ${w.prohibited_rows.join(", ")}` : ""}
                    </span>
                    <span>
                      <Wallet size={12} /> max <span className="cs-num">৳{w.max_total_budget_bdt.toLocaleString()}</span>
                    </span>
                  </div>
                </div>
                <div className="cs-row-actions" style={{ justifyContent: "flex-end" }}>
                  <button className="cs-btn cs-btn-sm" onClick={() => openEdit(w)} aria-label={`Edit ${w.movie_title}`}>
                    <Pencil size={12} /> Edit
                  </button>
                  <button className="cs-btn cs-btn-sm cs-btn-icon" onClick={() => togglePause(w)} aria-label={w.status === "active" ? "Pause" : "Resume"} title={w.status === "active" ? "Pause" : "Resume"}>
                    {w.status === "active" ? <Pause size={13} /> : <Play size={13} />}
                  </button>
                  <button
                    className={`cs-btn cs-btn-sm cs-btn-danger ${confirmDelete === w.id ? "" : "cs-btn-icon"}`}
                    onClick={() => remove(w)}
                    aria-label={confirmDelete === w.id ? "Confirm delete" : `Delete ${w.movie_title}`}
                    title="Delete"
                  >
                    <Trash2 size={13} />
                    {confirmDelete === w.id && "Confirm"}
                  </button>
                </div>
              </article>
            );
          })}
          {!visible.length && <div className="cs-card cs-empty">No {filter} watchlists.</div>}
        </div>
      )}

      <Drawer
        open={!!editor}
        onClose={close}
        eyebrow={editor?.mode === "edit" ? "Edit watchlist" : "New watchlist"}
        title={editor?.mode === "edit" ? editor.record.movie_title : editor?.draft.movie_title.trim() || "Track a release"}
        footer={
          <>
            {editor?.mode === "edit" && (
              <span className="cs-muted" style={{ marginRight: "auto", alignSelf: "center", fontSize: 12 }}>
                {changeCount ? `${changeCount} unsaved change${changeCount === 1 ? "" : "s"}` : "No changes"}
              </span>
            )}
            <button className="cs-btn cs-btn-ghost" onClick={close} type="button">
              Cancel
            </button>
            <button
              className="cs-btn cs-btn-primary"
              type="submit"
              form="cs-wl-form"
              disabled={saving || !editor?.draft.movie_title.trim() || (editor?.mode === "edit" && !changeCount)}
            >
              {editor?.mode === "edit" ? "Save changes" : "Add watchlist"}
            </button>
          </>
        }
      >
        {editor && (
          <form id="cs-wl-form" onSubmit={save}>
            <WatchlistForm draft={editor.draft} venues={venues} idPrefix="wl" onChange={(draft) => setEditor({ ...editor, draft } as EditorState)} />
          </form>
        )}
      </Drawer>
    </div>
  );
};
