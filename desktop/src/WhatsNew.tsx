import { useEffect, useRef, useState } from "react";
import { shortDate, type Highlight, type Notes } from "./api";
import { Icon } from "./components";

// v0.8.1: friendly release notes, from the engine's whatsnew/<version>.json files.
// Shown once after an update (WhatsNewSheet), previewed in the update banner, and
// listed in Settings → Updates (VersionHistory).

/** Screenshot: the copy bundled with the app (works offline), else the one on GitHub, else none. */
function Shot({ h, version }: { h: Highlight; version: string }) {
  const stem = (h.image ?? "").replace(/\.[a-z]+$/i, "");
  const local = `/whatsnew/${h.image_tag || version}-${stem}.webp`;
  const [src, setSrc] = useState(h.image ? local : "");
  if (!src) return null;
  return <img className="wn-shot" src={src} alt="" loading="lazy"
    onError={() => setSrc(src === local && h.image_url ? h.image_url : "")} />;
}

export function NotesView({ notes, onOpen, compact = false }: { notes: Notes; onOpen?: (target: string) => void; compact?: boolean }) {
  const [more, setMore] = useState(false);
  const extra = (notes.improvements?.length ?? 0) + (notes.fixes?.length ?? 0);
  return (
    <section className={`wn-notes${compact ? " compact" : ""}`}>
      <div className="wn-head">
        <span className="kicker">Version {notes.version} · {shortDate(notes.date)}</span>
        <h3>{notes.title}</h3>
        <p className="muted">{notes.summary}</p>
      </div>
      <div className="wn-cards">
        {notes.highlights.map((h) => (
          <div key={h.title} className="wn-card">
            {!compact && <Shot h={h} version={notes.version} />}
            <div className="wn-text">
              <b>{h.title}</b>
              <span>{h.text}</span>
              {onOpen && h.open && h.open !== "whatsnew" && (
                <button className="link-btn" onClick={() => onOpen(h.open!)}>Show me →</button>)}
            </div>
          </div>
        ))}
      </div>
      {extra > 0 && (
        <div className="wn-more">
          <button className="link-btn" onClick={() => setMore((m) => !m)} aria-expanded={more}>
            {more ? "Hide" : "Also improved and fixed"} ({extra})</button>
          {more && <ul>
            {notes.improvements.map((x) => <li key={x}>{x}</li>)}
            {notes.fixes.map((x) => <li key={x} className="fix">{x}</li>)}
          </ul>}
        </div>
      )}
    </section>
  );
}

/** Shown once, the first time a new version opens. */
export function WhatsNewSheet({ notes, current, onOpen, onClose }: { notes: Notes[]; current: string; onOpen: (t: string) => void; onClose: () => void }) {
  const done = useRef<HTMLButtonElement>(null);
  useEffect(() => { done.current?.focus(); }, []);
  useEffect(() => {
    const fn = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", fn);
    return () => window.removeEventListener("keydown", fn);
  }, [onClose]);
  return (
    <div className="wn-backdrop" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="wn-sheet" role="dialog" aria-modal="true" aria-label={`What's new in EarningsPulse ${current}`}>
        <div className="wn-top">
          <div><span className="kicker">What's new</span><h2 className="display small-d">EarningsPulse {current}</h2></div>
          <button className="icon-btn" onClick={onClose} aria-label="Close"><Icon name="x" size={16} /></button>
        </div>
        <div className="wn-body">
          {notes.map((n) => <NotesView key={n.version} notes={n} onOpen={(t) => { onOpen(t); onClose(); }} />)}
        </div>
        <div className="wn-foot">
          <span className="muted small">Find this again in Settings → Updates, or ⌘K "What's new".</span>
          <button ref={done} className="btn primary" onClick={onClose}>Got it</button>
        </div>
      </div>
    </div>
  );
}

/** Settings → Updates: every version, newest first, the latest one open. */
export function VersionHistory({ all, onOpen }: { all: Notes[]; onOpen: (t: string) => void }) {
  const [open, setOpen] = useState<string | null>(all[0]?.version ?? null);
  return (
    <div className="wn-history">
      {all.map((n) => (
        <div key={n.version} className={`wn-hrow${open === n.version ? " on" : ""}`}>
          <button className="wn-htoggle" onClick={() => setOpen(open === n.version ? null : n.version)} aria-expanded={open === n.version}>
            <b>{n.version}</b><span>{n.title}</span><span className="muted small">{shortDate(n.date)}</span>
            <span className="chev">{open === n.version ? "▾" : "▸"}</span>
          </button>
          {open === n.version && <NotesView notes={n} onOpen={onOpen} />}
        </div>
      ))}
      <p className="muted small">Earlier versions (0.2 to 0.4) are described on the project's GitHub releases page.</p>
    </div>
  );
}
