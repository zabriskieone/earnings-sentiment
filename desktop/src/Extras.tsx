import { useEffect, useMemo, useRef, useState } from "react";
import { api, openExternal, type Company, type UpdateInfo } from "./api";
import { AppMark, Icon } from "./components";

// v0.5: update banner, first-run tour, command palette (⌘K), keyboard shortcuts.

export const IS_MAC = typeof navigator !== "undefined" && /Mac/.test(navigator.platform || navigator.userAgent);
export const MOD = IS_MAC ? "⌘" : "Ctrl+";

export const SHORTCUTS: [string, string][] = [
  [`${MOD}K`, "Search companies and commands"],
  [`${MOD}1 … ${MOD}5`, "Analyze, Portfolio, Models, Guide, Settings"],
  [`${MOD},`, "Settings"],
  [`${MOD}+  /  ${MOD}−  /  ${MOD}0`, "Larger, smaller, normal text"],
  ["Esc", "Close a dialog"],
  ["Tab / Shift+Tab", "Move between buttons and fields"],
];

// ---------------------------------------------------------------- update banner
export function UpdateBanner({ info, onDismiss }: { info: UpdateInfo; onDismiss: () => void }) {
  return (
    <div className="update-banner" role="status">
      <Icon name="download" size={16} />
      <span><b>EarningsPulse {info.latest} is available.</b> <span className="muted">You have {info.current}.</span></span>
      <div className="row">
        <button className="btn primary small" onClick={() => openExternal(info.download_url || info.url || "")}>Download</button>
        {info.url && <button className="btn ghost small" onClick={() => openExternal(info.url!)}>What's new</button>}
        <button className="icon-btn" onClick={onDismiss} aria-label="Hide until the next version"><Icon name="x" size={15} /></button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- first-run tour
export type TourStep = { title: string; body: string; nav?: string; icon: string };

export const TOUR: TourStep[] = [
  { icon: "spark", title: "Welcome to EarningsPulse",
    body: "It reads the quarterly reports US companies file with the SEC and turns them into two things: how management's tone is changing, and how healthy the business looks. Everything runs on this Mac." },
  { icon: "settings", nav: "settings", title: "First, tell the SEC who you are",
    body: "The SEC asks every app that downloads filings for a name and e-mail. Enter yours in Settings; it is sent only to sec.gov." },
  { icon: "analyze", nav: "analyze", title: "Analyze any company",
    body: "Search by ticker or name. The first analysis of a company takes about a minute while filings download; after that it opens in seconds. The tabs cover health, tone, and what changed in the text since last quarter." },
  { icon: "star", nav: "portfolio", title: "Follow your portfolio",
    body: "Add the companies you own. While the app is open it checks the SEC every 30 minutes, notifies you when results or a new report come out, and analyses new reports automatically. Tick 2–3 rows to compare them side by side." },
  { icon: "models", nav: "models", title: "Optional: an AI tone model",
    body: "Tone works out of the box with a finance word list. For sharper results, download one of the small AI models on the Models screen (about 70–250 MB, runs offline)." },
  { icon: "guide", nav: "guide", title: "Stuck? Open the Guide",
    body: `Every chart has a "How to read this" link, and the Guide explains each measure in plain English. Press ${MOD}K any time to jump to a company or a screen.` },
];

export function Tour({ step, setStep, onClose }: { step: number; setStep: (n: number) => void; onClose: () => void }) {
  const s = TOUR[step];
  const last = step === TOUR.length - 1;
  const next = useRef<HTMLButtonElement>(null);
  useEffect(() => { next.current?.focus(); }, [step]);
  useEffect(() => {
    const fn = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowRight" && !last) setStep(step + 1);
      else if (e.key === "ArrowLeft" && step > 0) setStep(step - 1);
    };
    window.addEventListener("keydown", fn);
    return () => window.removeEventListener("keydown", fn);
  }, [step, last, onClose, setStep]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="card tour" role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-body">
        <div className="tour-icon">{step === 0 ? <AppMark size={46} /> : <Icon name={s.icon} size={26} />}</div>
        <span className="muted tiny">Step {step + 1} of {TOUR.length}</span>
        <h2 id="tour-title">{s.title}</h2>
        <p id="tour-body">{s.body}</p>
        <div className="tour-dots" aria-hidden="true">{TOUR.map((_, i) => <span key={i} className={i === step ? "on" : ""} />)}</div>
        <div className="row between tour-foot">
          <button className="link-btn" onClick={onClose}>{last ? "" : "Skip tour"}</button>
          <div className="row">
            {step > 0 && <button className="btn ghost" onClick={() => setStep(step - 1)}>Back</button>}
            <button ref={next} className="btn primary" onClick={() => (last ? onClose() : setStep(step + 1))}>{last ? "Get started" : "Next"}</button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- command palette
export type Command = { id: string; label: string; hint?: string; icon: string; run: () => void };

export function CommandPalette({ commands, secOk, openCompany, onClose }: {
  commands: Command[]; secOk: boolean; openCompany: (c: Company) => void; onClose: () => void;
}) {
  const [q, setQ] = useState("");
  const [companies, setCompanies] = useState<Company[]>([]);
  const [sel, setSel] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => { input.current?.focus(); }, []);

  useEffect(() => {
    const term = q.trim();
    if (!secOk || term.length < 1) { setCompanies([]); return; }
    let live = true;
    const t = window.setTimeout(() => {
      api<Company[]>(`/api/companies?q=${encodeURIComponent(term)}&limit=6`).then((r) => live && setCompanies(r)).catch(() => {});
    }, 120);
    return () => { live = false; window.clearTimeout(t); };
  }, [q, secOk]);

  const items: Command[] = useMemo(() => {
    const ql = q.trim().toLowerCase();
    const cmds = commands.filter((c) => !ql || c.label.toLowerCase().includes(ql) || (c.hint ?? "").toLowerCase().includes(ql));
    const cos: Command[] = companies.map((c) => ({ id: "co:" + c.ticker, label: `${c.ticker} · ${c.name}`, hint: "Analyze", icon: "analyze",
      run: () => openCompany(c) }));
    // an exact ticker wins; otherwise matching commands come before other companies
    const exact = cos.filter((c) => c.id === "co:" + ql.toUpperCase());
    const rest = cos.filter((c) => !exact.includes(c));
    return (ql ? [...exact, ...cmds, ...rest] : cmds).slice(0, 12);
  }, [q, companies, commands, openCompany]);
  useEffect(() => { setSel(0); }, [q, companies.length]);
  useEffect(() => { list.current?.querySelector(".on")?.scrollIntoView({ block: "nearest" }); }, [sel]);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") { e.preventDefault(); onClose(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(items.length - 1, s + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
    else if (e.key === "Enter" && items[sel]) { e.preventDefault(); onClose(); items[sel].run(); }
  };

  return (
    <div className="overlay top" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="card palette" role="dialog" aria-modal="true" aria-label="Search companies and commands">
        <div className="palette-input">
          <Icon name="search" size={17} />
          <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} aria-label="Search companies and commands"
            placeholder={secOk ? "Type a ticker or company, or a command…" : "Type a command…"}
            role="combobox" aria-expanded="true" aria-controls="palette-list" aria-activedescendant={items[sel] ? `pi-${items[sel].id}` : undefined} />
          <kbd>esc</kbd>
        </div>
        <div className="palette-list" id="palette-list" role="listbox" ref={list}>
          {items.length === 0 && <p className="muted small palette-empty">{q.trim() ? "Nothing matches." : "Start typing."}</p>}
          {items.map((c, i) => (
            <button key={c.id} id={`pi-${c.id}`} role="option" aria-selected={i === sel} className={i === sel ? "on" : ""}
              onMouseEnter={() => setSel(i)} onClick={() => { onClose(); c.run(); }}>
              <Icon name={c.icon} size={16} /><span>{c.label}</span>{c.hint && <span className="muted tiny">{c.hint}</span>}
            </button>
          ))}
        </div>
        <div className="palette-foot muted tiny"><span>↑↓ to choose</span><span>↵ to open</span><span>{MOD}K to open from anywhere</span></div>
      </div>
    </div>
  );
}
