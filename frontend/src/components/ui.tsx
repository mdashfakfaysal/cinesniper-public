import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, CheckCircle2, X } from "lucide-react";
import type { Movie } from "../types";

/* ── Poster ─────────────────────────────────────────────────────────────── */
export const Poster: React.FC<{
  movie?: Pick<Movie, "title" | "poster_url"> | null;
  title?: string;
  className?: string;
  eager?: boolean;
  children?: React.ReactNode;
}> = ({ movie, title, className, eager, children }) => {
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const src = movie?.poster_url || "";
  const label = movie?.title ?? title ?? "";
  useEffect(() => {
    setLoaded(false);
    setFailed(false);
  }, [src]);
  return (
    <div className={`cs-poster ${className ?? ""}`}>
      {(!src || failed || !loaded) && (
        <div className="cs-poster-fallback" aria-hidden="true">
          {label}
        </div>
      )}
      {src && !failed && (
        <img
          src={src}
          alt={`${label} poster`}
          loading={eager ? "eager" : "lazy"}
          decoding="async"
          referrerPolicy="no-referrer"
          className={loaded ? "loaded" : ""}
          onLoad={() => setLoaded(true)}
          onError={() => setFailed(true)}
        />
      )}
      {children}
    </div>
  );
};

/** Blurred backdrop that fades in once the image is decoded. */
export const Backdrop: React.FC<{ src?: string }> = ({ src }) => {
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    setLoaded(false);
    if (!src) return;
    const img = new Image();
    img.referrerPolicy = "no-referrer";
    img.onload = () => setLoaded(true);
    img.src = src;
  }, [src]);
  if (!src) return null;
  return <div className={`cs-hero-backdrop ${loaded ? "loaded" : ""}`} style={{ backgroundImage: loaded ? `url("${src}")` : undefined }} aria-hidden="true" />;
};

/* ── Switch ─────────────────────────────────────────────────────────────── */
export const Switch: React.FC<{ checked: boolean; onChange: (v: boolean) => void; label: React.ReactNode; disabled?: boolean }> = ({
  checked,
  onChange,
  label,
  disabled,
}) => (
  <label className="cs-switch">
    <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
    <span className="cs-switch-track" aria-hidden="true" />
    <span>{label}</span>
  </label>
);

/* ── Stepper ────────────────────────────────────────────────────────────── */
export const Stepper: React.FC<{ value: number; min: number; max: number; onChange: (v: number) => void; label: string }> = ({
  value,
  min,
  max,
  onChange,
  label,
}) => (
  <div className="cs-stepper" role="group" aria-label={label}>
    <button type="button" aria-label={`Decrease ${label}`} onClick={() => onChange(Math.max(min, value - 1))} disabled={value <= min}>
      −
    </button>
    <output aria-live="polite">{value}</output>
    <button type="button" aria-label={`Increase ${label}`} onClick={() => onChange(Math.min(max, value + 1))} disabled={value >= max}>
      +
    </button>
  </div>
);

/* ── SimTag — the literal [SIMULATED] marker ───────────────────────────── */
export const SimTag: React.FC<{ className?: string }> = ({ className }) => (
  <span className={`cs-sim-tag ${className ?? ""}`} title="Dry-Run simulated data — no real booking or charge">
    [SIMULATED]
  </span>
);

/* ── Drawer ─────────────────────────────────────────────────────────────── */
export const Drawer: React.FC<{
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  eyebrow?: React.ReactNode;
  footer?: React.ReactNode;
  children: React.ReactNode;
  labelId?: string;
}> = ({ open, onClose, title, eyebrow, footer, children, labelId = "cs-drawer-title" }) => {
  const panelRef = useRef<HTMLDivElement>(null);
  const restoreRef = useRef<Element | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    restoreRef.current = document.activeElement;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const t = window.setTimeout(() => panelRef.current?.focus(), 30);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCloseRef.current();
      if (e.key === "Tab" && panelRef.current) {
        const f = panelRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        );
        if (!f.length) return;
        const first = f[0];
        const last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      window.clearTimeout(t);
      document.body.style.overflow = prevOverflow;
      document.removeEventListener("keydown", onKey);
      (restoreRef.current as HTMLElement | null)?.focus?.();
    };
  }, [open]);

  if (!open) return null;
  // Portal to <body>: animated ancestors (transform) would otherwise become the
  // containing block for this position:fixed panel.
  return createPortal(
    <>
      <div className="cs-drawer-scrim" onClick={onClose} aria-hidden="true" />
      <div className="cs-drawer" role="dialog" aria-modal="true" aria-labelledby={labelId} ref={panelRef} tabIndex={-1}>
        <div className="cs-drawer-head">
          <div>
            {eyebrow && <div className="cs-eyebrow">{eyebrow}</div>}
            <h2 className="cs-drawer-title" id={labelId}>
              {title}
            </h2>
          </div>
          <button className="cs-btn cs-btn-ghost cs-btn-icon" onClick={onClose} aria-label="Close panel">
            <X size={18} />
          </button>
        </div>
        <div className="cs-drawer-body">{children}</div>
        {footer && <div className="cs-drawer-foot">{footer}</div>}
      </div>
    </>,
    document.body
  );
};

/* ── Toasts ─────────────────────────────────────────────────────────────── */
type ToastKind = "ok" | "error";
interface ToastItem {
  id: number;
  kind: ToastKind;
  text: string;
}
const ToastCtx = createContext<(text: string, kind?: ToastKind) => void>(() => undefined);

export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [items, setItems] = useState<ToastItem[]>([]);
  const seq = useRef(0);
  const push = useCallback((text: string, kind: ToastKind = "ok") => {
    const id = ++seq.current;
    setItems((prev) => [...prev.slice(-3), { id, kind, text }]);
    window.setTimeout(() => setItems((prev) => prev.filter((t) => t.id !== id)), kind === "error" ? 7000 : 3800);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="cs-toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`cs-toast ${t.kind}`}>
            {t.kind === "ok" ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
            <span>{t.text}</span>
            <button className="cs-chip-x" aria-label="Dismiss" onClick={() => setItems((prev) => prev.filter((x) => x.id !== t.id))}>
              <X size={10} />
            </button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
};

export const useToast = () => useContext(ToastCtx);

/** Turn a thrown API error ("422: {json}") into a short readable sentence. */
export function errorText(e: unknown): string {
  const raw = e instanceof Error ? e.message : String(e);
  const m = raw.match(/^(\d{3}):\s*([\s\S]*)$/);
  if (!m) return raw;
  try {
    const body = JSON.parse(m[2]);
    const detail = body?.detail;
    if (typeof detail === "string") return `${detail} (${m[1]})`;
    if (Array.isArray(detail)) return `${detail.map((d: { msg?: string; loc?: unknown[] }) => `${(d.loc ?? []).slice(-1)[0] ?? ""} ${d.msg ?? ""}`.trim()).join("; ")} (${m[1]})`;
  } catch {
    /* fall through */
  }
  return `${m[2].slice(0, 160)} (${m[1]})`;
}
