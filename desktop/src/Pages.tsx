import { isWeb } from "./webstore";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, copyText, getEngine, isTauri, openExternal, pickBackupFile, pickFolder, revealFile, TEXT_SCALES, useDataDir, type Guide, type Settings, type Storage, type UpdateInfo, type Notes } from "./api";
import { NotesView, VersionHistory } from "./WhatsNew";
import { AISettings } from "./AI";
import { SHORTCUTS } from "./Extras";
import { Icon, fmtBytes } from "./components";

// ================================================================ Guide
const CHART_GROUPS: { id: string; title: string; icon: string; blurb: string; keys: string[] }[] = [
  { id: "financials", title: "Financial charts", icon: "analyze", blurb: "What the company sold, kept and generated.",
    keys: ["revenue", "growth", "margins", "cash", "balance"] },
  { id: "sentiment", title: "Sentiment charts", icon: "spark", blurb: "How management talks about the results.",
    keys: ["tone", "tone_sources", "lm_mdna", "risk_length", "changes"] },
  { id: "health", title: "Health charts", icon: "check", blurb: "Overall financial strength and whether it is improving.",
    keys: ["gauge", "pillars", "fscore", "redflags", "health", "insiders"] },
];

const TABS_EXPLAINED: [string, string][] = [
  ["Overview", "The verdict for the latest quarter: every signal in plain English, the health score, revenue and tone at a glance."],
  ["Financials", "Revenue, growth, margins, cash flow and the balance sheet, plus a quarter-by-quarter table."],
  ["Sentiment", "Tone over time, by document and method, cautious language, risk factors, and the sentences behind the scores."],
  ["Health", "The 0-100 health score, its five pillars, the Piotroski F-Score and every metric behind them."],
  ["Sources", "A link to every filing used, so any figure can be checked against the original."],
];

export function GuidePage({ guide, target, clearTarget }: { guide: Guide | null; target: string | null; clearTarget: () => void }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [active, setActive] = useState("start");
  const contentRef = useRef<HTMLDivElement>(null);

  // jump to a chart or section requested from elsewhere (e.g. "Open in Guide")
  useEffect(() => {
    if (!target || !guide) return;
    if (guide.charts[target]) setOpen((o) => ({ ...o, [target]: true }));
    window.setTimeout(() => {
      document.getElementById(`g-${target}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
      clearTarget();
    }, 60);
  }, [target, guide, clearTarget]);

  // highlight the section in view in the table of contents
  useEffect(() => {
    const root = contentRef.current?.closest(".main");
    if (!root) return;
    const onScroll = () => {
      const ids = ["start", "dashboard", ...CHART_GROUPS.map((g) => g.id), "glossary"];
      let cur = ids[0];
      for (const id of ids) {
        const el = document.getElementById(`g-${id}`);
        if (el && el.getBoundingClientRect().top < 280) cur = id;
      }
      setActive(cur);
    };
    root.addEventListener("scroll", onScroll);
    return () => root.removeEventListener("scroll", onScroll);
  }, [guide]);

  const ql = q.trim().toLowerCase();
  const chartHit = (k: string) => {
    const g = guide?.charts[k];
    return !ql || (g && [g.title, g.what, g.read, g.good, ...(g.terms || [])].join(" ").toLowerCase().includes(ql));
  };
  const terms = useMemo(() => Object.entries(guide?.glossary ?? {})
    .filter(([t, d]) => !ql || (t + " " + d).toLowerCase().includes(ql))
    .sort(([a], [b]) => a.localeCompare(b, undefined, { sensitivity: "base" })), [guide, ql]);
  const byLetter = useMemo(() => {
    const m: Record<string, [string, string][]> = {};
    for (const [t, d] of terms) {
      const L = /[a-z]/i.test(t[0]) ? t[0].toUpperCase() : "#";
      (m[L] ||= []).push([t, d]);
    }
    return m;
  }, [terms]);

  if (!guide) return <div className="page"><p className="muted">Loading…</p></div>;
  const go = (id: string) => document.getElementById(`g-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  const chartCount = CHART_GROUPS.reduce((n, g) => n + g.keys.filter(chartHit).length, 0);
  const setAll = (v: boolean) => setOpen(Object.fromEntries(Object.keys(guide.charts).map((k) => [k, v])));

  return (
    <div className="page guide-page" ref={contentRef}>
      <div className="page-head" data-tauri-drag-region>
        <h2 data-tauri-drag-region>Guide</h2>
        <p className="muted" data-tauri-drag-region>How to read every number and chart in EarningsPulse, in plain English.</p>
      </div>
      <div className="guide-layout">
        <nav className="toc card" aria-label="Guide contents">
          <div className="search small"><Icon name="search" size={15} /><input placeholder="Search the guide" aria-label="Search the guide" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          {q && <p className="muted small">{chartCount} charts · {terms.length} terms</p>}
          {!q && <button className={active === "start" ? "on" : ""} onClick={() => go("start")}><Icon name="book" size={15} /> Start here</button>}
          {!q && <button className={active === "dashboard" ? "on" : ""} onClick={() => go("dashboard")}><Icon name="analyze" size={15} /> Reading the dashboard</button>}
          {CHART_GROUPS.map((g) => (
            <button key={g.id} className={active === g.id ? "on" : ""} onClick={() => go(g.id)}><Icon name={g.icon} size={15} /> {g.title}</button>
          ))}
          <button className={active === "glossary" ? "on" : ""} onClick={() => go("glossary")}><Icon name="guide" size={15} /> Glossary A–Z</button>
        </nav>

        <div className="guide-content">
          {!q && (
            <>
              <section id="g-start" className="g-section">
                <h3>Start here</h3>
                <div className="primer">
                  {[["The numbers", "What the company sold (revenue), what it kept (margins, net income) and the cash it generated. Compare with the same quarter last year: many businesses are seasonal."],
                    ["The words", "Management explains the results in writing. The tone index measures how upbeat or cautious that language is. A change in tone can come before a change in the numbers."],
                    ["The health", "The health score (0-100) and the F-Score (0-9) summarise financial strength and whether it is improving."],
                    ["The verdict", "“What changed” lists every signal; the overall direction counts positives against negatives. Every figure links to its filing."]].map(([t, d], i) => (
                    <div key={t} className="card primer-card"><div className="n">{i + 1}</div><b>{t}</b><span>{d}</span></div>
                  ))}
                </div>
                <h4>Quick reference</h4>
                <div className="refs">
                  <div className="card ref">
                    <b>Tone index</b>
                    <div className="scale tone"><span>-1</span><div /><span>0</span><div /><span>+1</span></div>
                    <p className="muted small">Negative ← neutral → positive. Watch the change between quarters more than the level.</p>
                  </div>
                  <div className="card ref">
                    <b>Health score</b>
                    <div className="bands"><span className="b weak">0-39 Weak</span><span className="b mixed">40-54 Mixed</span><span className="b ok">55-74 Healthy</span><span className="b strong">75+ Strong</span></div>
                  </div>
                  <div className="card ref">
                    <b>Piotroski F-Score</b>
                    <div className="bands"><span className="b weak">0-3 Weak</span><span className="b mixed">4-6 Average</span><span className="b strong">7-9 Strong</span></div>
                  </div>
                </div>
              </section>

              <section id="g-dashboard" className="g-section">
                <h3>Reading the dashboard</h3>
                <div className="tab-list">
                  {TABS_EXPLAINED.map(([t, d]) => <div key={t} className="tab-row"><span className="tab-chip">{t}</span><span>{d}</span></div>)}
                </div>
              </section>
            </>
          )}

          {CHART_GROUPS.map((grp) => {
            const keys = grp.keys.filter(chartHit);
            if (!keys.length) return null;
            return (
              <section key={grp.id} id={`g-${grp.id}`} className="g-section">
                <div className="row between"><h3>{grp.title}</h3>
                  <div className="row"><button className="link-btn small" onClick={() => setAll(true)}>Expand all</button>
                    <button className="link-btn small" onClick={() => setAll(false)}>Collapse all</button></div></div>
                <p className="muted">{grp.blurb}</p>
                <div className="accordion">
                  {keys.map((k) => {
                    const g = guide.charts[k];
                    const isOpen = !!open[k] || !!ql;
                    return (
                      <div key={k} id={`g-${k}`} className={isOpen ? "acc open" : "acc"}>
                        <button className="acc-head" aria-expanded={isOpen} onClick={() => setOpen((o) => ({ ...o, [k]: !o[k] }))}>
                          <div><b>{g.title}</b><span>{g.what}</span></div>
                          <span className="chev">⌄</span>
                        </button>
                        {isOpen && (
                          <div className="acc-body">
                            <div className="acc-grid">
                              <div><h5>How to read it</h5><p>{g.read}</p></div>
                              <div><h5>What good looks like</h5><p>{g.good}</p></div>
                            </div>
                            {g.terms && g.terms.length > 0 && (
                              <div className="term-chips">
                                {g.terms.map((t) => <button key={t} className="term-chip" title={guide.glossary[t]} onClick={() => { setQ(""); window.setTimeout(() => document.getElementById(`t-${t}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 30); }}>{t}</button>)}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })}

          <section id="g-glossary" className="g-section">
            <h3>Glossary A–Z</h3>
            {!q && (
              <div className="letters">
                {Object.keys(byLetter).map((L) => <button key={L} onClick={() => document.getElementById(`l-${L}`)?.scrollIntoView({ behavior: "smooth", block: "start" })}>{L}</button>)}
              </div>
            )}
            {terms.length === 0 && <p className="muted">No matching terms.</p>}
            {Object.entries(byLetter).map(([L, items]) => (
              <div key={L} id={`l-${L}`} className="letter-group">
                <div className="letter">{L}</div>
                <div className="gloss">
                  {items.map(([t, d]) => <div key={t} id={`t-${t}`} className="card term"><b>{t}</b><span>{d}</span></div>)}
                </div>
              </div>
            ))}
          </section>
        </div>
      </div>
    </div>
  );
}

// ================================================================ Settings
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function SettingsPage({ settings, onSaved, theme, setTheme, goModels, textScale, setTextScale, startTour, update, checkUpdate, reloadWatch, glass, setGlass, section, history, openWhatsNew, showMe }: {
  settings: Settings | null; onSaved: (s: Settings) => void; theme: Settings["theme"];
  setTheme: (t: Settings["theme"]) => void; goModels: () => void;
  textScale: number; setTextScale: (v: number) => void; startTour: () => void;
  update: UpdateInfo | null; checkUpdate: (force?: boolean) => Promise<UpdateInfo>; reloadWatch: () => Promise<void>;
  glass: Settings["glass"]; setGlass: (g: Settings["glass"]) => void;
  section?: { id: string; at: number } | null; history: Notes[]; openWhatsNew: () => void; showMe: (t: string) => void;
}) {
  const [sec, setSec] = useState<string>(section?.id ?? (isWeb ? "appearance" : "identity"));
  useEffect(() => { if (section) setSec(section.id); }, [section]);
  const [backupMsg, setBackupMsg] = useState<{ ok: boolean; text: string; path?: string } | null>(null);
  const [diag, setDiag] = useState("");
  const [diagMsg, setDiagMsg] = useState("");
  const [checking, setChecking] = useState(false);
  const [avKey, setAvKey] = useState("");
  const [avBusy, setAvBusy] = useState(false);
  const [avMsg, setAvMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const cal = settings?.calendar;
  const saveAvKey = async (key: string) => {
    setAvBusy(true); setAvMsg(null);
    try {
      const s = await api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ alpha_vantage_key: key }) });
      onSaved(s); setAvKey("");
      setAvMsg(!key ? { ok: true, text: "Key removed. Dates are estimated again." }
        : s.calendar.error ? { ok: false, text: s.calendar.error }
        : { ok: true, text: `Connected: confirmed dates for ${s.calendar.companies.toLocaleString()} companies.` });
    } catch (e: any) { setAvMsg({ ok: false, text: String(e.message || e) }); }
    setAvBusy(false);
  };
  const refreshCalendar = async () => {
    setAvBusy(true); setAvMsg(null);
    try {
      await api("/api/calendar/refresh", { method: "POST" });
      onSaved(await api<Settings>("/api/settings"));
      setAvMsg({ ok: true, text: "Calendar updated." });
    } catch (e: any) { setAvMsg({ ok: false, text: String(e.message || e) }); }
    setAvBusy(false);
  };
  const restoreInput = useRef<HTMLInputElement>(null);

  async function backupNow() {
    setBackupMsg(null);
    try {
      if (isTauri()) {
        const { path } = await api<{ path: string }>("/api/backup", { method: "POST" });
        setBackupMsg({ ok: true, text: "Backup saved to your Downloads folder.", path });
      } else {
        const e = await getEngine();
        const r = await fetch(e.url + "/api/backup.zip", { headers: { "X-EP-Token": e.token } });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(await r.blob());
        a.download = "EarningsPulse backup.zip";
        a.click();
        setBackupMsg({ ok: true, text: "Backup downloaded." });
      }
    } catch (e: any) { setBackupMsg({ ok: false, text: e.message }); }
  }

  async function finishRestore(r: { restored: string[]; backup_created?: string }) {
    const s = await api<Settings>("/api/settings");
    onSaved(s); setTheme(s.theme); setTextScale(s.text_scale || 1);
    await reloadWatch().catch(() => {});
    setBackupMsg({ ok: true, text: `Restored ${r.restored.length} item${r.restored.length === 1 ? "" : "s"} from the backup made ${r.backup_created?.replace("T", " at ") ?? ""}. Your previous data was saved in the backups folder first.` });
  }

  async function restore() {
    setBackupMsg(null);
    if (!isTauri()) { restoreInput.current?.click(); return; }
    const path = await pickBackupFile();
    if (!path) return;
    if (!window.confirm("Replace your portfolio, alerts and recent analyses with the ones in this backup?\n\nYour current data is saved first, so this can be undone.")) return;
    try { await finishRestore(await api("/api/backup/restore", { method: "POST", body: JSON.stringify({ path }) })); }
    catch (e: any) { setBackupMsg({ ok: false, text: e.message }); }
  }

  async function restoreFromInput(file: File | undefined) {
    if (!file) return;
    try {
      await finishRestore(await api("/api/backup/restore", { method: "POST", body: await file.arrayBuffer(), headers: { "Content-Type": "application/zip" } }));
    } catch (e: any) { setBackupMsg({ ok: false, text: e.message }); }
    if (restoreInput.current) restoreInput.current.value = "";
  }

  async function copyDiagnostics() {
    setDiagMsg("");
    try {
      const { text } = await api<{ text: string }>("/api/diagnostics");
      setDiag(text);
      setDiagMsg((await copyText(text)) ? "Copied. Paste it into a message or e-mail to whoever is helping you." : "Select the text below and copy it.");
    } catch (e: any) { setDiagMsg(e.message); }
  }

  async function runUpdateCheck() {
    setChecking(true);
    try { await checkUpdate(true); } catch { /* shown below */ }
    setChecking(false);
  }

  const [name, setName] = useState(settings?.sec_name ?? "");
  const [email, setEmail] = useState(settings?.sec_email ?? "");
  const [touched, setTouched] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [storage, setStorage] = useState<Storage | null>(null);
  const [defaultDir, setDefaultDir] = useState("");
  const [logFile, setLogFile] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => { setName(settings?.sec_name ?? ""); setEmail(settings?.sec_email ?? ""); }, [settings?.sec_name, settings?.sec_email]);
  const loadStorage = () => api<Storage>("/api/storage").then(setStorage).catch(() => {});
  useEffect(() => {
    loadStorage();
    getEngine().then((e) => { setLogFile(e.log_file || ""); setDefaultDir(e.default_data_dir || ""); });
  }, []);

  const nameOk = name.trim().length > 1;
  const emailOk = EMAIL_RE.test(email.trim());
  const changed = name.trim() !== (settings?.sec_name ?? "") || email.trim() !== (settings?.sec_email ?? "");

  async function save() {
    setTouched(true);
    if (!nameOk || !emailOk) return;
    try {
      const s = await api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ sec_name: name, sec_email: email }) });
      onSaved(s);
      setMsg({ ok: true, text: "Saved. You can now analyze any company." });
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
    }
  }

  async function changeLocation() {
    const folder = await pickFolder("Choose where EarningsPulse keeps filings, models and AI summaries");
    if (!folder || !storage) return;
    const total = Object.values(storage.sizes).reduce((a, b) => a + b, 0);
    if (!window.confirm(`Move ${fmtBytes(total)} of EarningsPulse data to\n${folder.replace(/\/$/, "")}/EarningsPulse ?\n\nThe app will restart when it's done.`)) return;
    setBusy("Moving your data…");
    try {
      const r = await api<{ data_dir: string }>("/api/storage/move", { method: "POST", body: JSON.stringify({ target: folder, remove_old: true }) });
      await useDataDir(r.data_dir);
      setBusy(isTauri() ? "Restarting…" : "");
      loadStorage();
    } catch (e: any) {
      setBusy("");
      setMsg({ ok: false, text: e.message });
    }
  }

  async function resetLocation() {
    if (!defaultDir || !window.confirm(`Move EarningsPulse data back to the standard location?\n${defaultDir}`)) return;
    setBusy("Moving your data…");
    try {
      const r = await api<{ data_dir: string }>("/api/storage/move", { method: "POST", body: JSON.stringify({ target: defaultDir, remove_old: true }) });
      await useDataDir(r.data_dir);
    } catch (e: any) {
      setBusy("");
      setMsg({ ok: false, text: e.message });
    }
  }

  async function clearCache() {
    if (!window.confirm("Delete downloaded filings? They are downloaded again when needed. Models and settings are kept.")) return;
    setStorage(await api<Storage>("/api/storage/clear-cache", { method: "POST" }));
  }

  const sizes = storage?.sizes;
  const total = sizes ? Object.values(sizes).reduce((a, b) => a + b, 0) : 0;
  const rows: { key: keyof Storage["sizes"]; label: string; sub: string; action?: JSX.Element }[] = [
    { key: "filings", label: "Downloaded filings", sub: "SEC filings, financial data and logos (re-downloaded when needed)",
      action: <button className="btn ghost small" onClick={clearCache} disabled={!sizes?.filings}>Clear</button> },
    { key: "models", label: "AI models", sub: "Tone models you have downloaded", action: <button className="btn ghost small" onClick={goModels}>Manage</button> },
    { key: "summaries", label: "AI summaries", sub: "Written by the local summary model (Phase 2)" },
    { key: "logs", label: "Logs", sub: "Engine log for troubleshooting" },
  ];

  const cap = (x: string) => x[0].toUpperCase() + x.slice(1);
  const sinceText = (t: number | null | undefined) => {
    if (!t) return "No backup yet";
    const d = Math.floor((Date.now() / 1000 - t) / 86400);
    return d <= 0 ? "Last backup today" : `Last backup ${d} day${d > 1 ? "s" : ""} ago`;
  };
  const SECTIONS: { id: string; name: string; status: string; warn?: boolean; icon: string }[] = [
    { id: "identity", name: "SEC identity", icon: "user", status: settings?.sec_user_agent_valid ? "Set · sent only to sec.gov" : "Needed to analyse", warn: !settings?.sec_user_agent_valid },
    { id: "appearance", name: "Appearance", icon: "sun", status: `${cap(theme)} · ${cap(glass)} glass` },
    { id: "models", name: "Tone models", icon: "models", status: settings?.active_model ? (settings.active_model_name || settings.active_model) : "Word list only" },
    { id: "ai", name: "AI summaries", icon: "spark", status: settings?.ai ? ({ off: "Off", apple: "Apple Intelligence", local: "Open model on this Mac", claude: "Claude (your key)" } as const)[settings.ai.engine] : "Off" },
    { id: "data", name: "Data sources", icon: "pulse", status: cal?.has_key ? (cal.error ? "Earnings calendar: needs attention" : "Confirmed earnings dates") : "Earnings dates estimated", warn: !!(cal?.has_key && cal.error) },
    { id: "storage", name: "Storage", icon: "folder", status: `${fmtBytes(total)} in total` },
    { id: "backup", name: "Backup", icon: "download", status: sinceText(settings?.last_backup), warn: !settings?.last_backup },
    { id: "help", name: "Help", icon: "help", status: "Tour, diagnostics, shortcuts" },
    { id: "updates", name: "Updates & about", icon: "refresh", status: update?.newer ? `${update.latest} available` : `Version ${update?.current ?? settings?.version ?? ""}`.trim(), warn: !!update?.newer },
  ].filter((x) => !isWeb || ["appearance", "help"].includes(x.id)); // the rest are Mac-only

  return (
    <div className="page settings-page">
      <div className="page-head" data-tauri-drag-region><h2 data-tauri-drag-region>Settings</h2></div>
      <div className="settings-layout">
        <nav className="settings-nav" aria-label="Settings sections">
          {SECTIONS.map((x) => (
            <button key={x.id} className={sec === x.id ? "on" : ""} onClick={() => setSec(x.id)} aria-current={sec === x.id ? "page" : undefined}>
              <Icon name={x.icon} size={16} />
              <span><b>{x.name}</b><small className={x.warn ? "warn" : ""}>{x.status}</small></span>
            </button>
          ))}
        </nav>
        <div className="settings-panel">
          {sec === "identity" && (<>
      <div className="card setting">
        <h3>Your SEC identity</h3>
        <p className="muted">The SEC asks every app that downloads filings to identify itself
          (<button className="link-btn inline" onClick={() => openExternal("https://www.sec.gov/os/accessing-edgar-data")}>SEC policy</button>).
          This is only sent to sec.gov and stored on this Mac.</p>
        <div className="form-grid">
          <label className="form-field">
            <span>Name</span>
            <div className={`input-icon ${touched && !nameOk ? "bad" : ""}`}><Icon name="user" size={16} />
              <input value={name} placeholder="Jane Doe" autoComplete="name" onChange={(e) => { setName(e.target.value); setMsg(null); }} onBlur={() => setTouched(true)} /></div>
            {touched && !nameOk && <small className="error">Please enter your name.</small>}
          </label>
          <label className="form-field">
            <span>E-mail</span>
            <div className={`input-icon ${touched && !emailOk ? "bad" : ""}`}><Icon name="mail" size={16} />
              <input value={email} type="email" placeholder="jane@example.com" autoComplete="email" onChange={(e) => { setEmail(e.target.value); setMsg(null); }}
                onBlur={() => setTouched(true)} onKeyDown={(e) => e.key === "Enter" && save()} /></div>
            {touched && !emailOk && <small className="error">Please enter a valid e-mail address.</small>}
          </label>
        </div>
        <div className="row between form-foot">
          <span className="muted small">{nameOk && emailOk ? <>Sent to the SEC as: <code>{name.trim()} {email.trim()}</code></> : "Both fields are required."}</span>
          <button className="btn primary" onClick={save} disabled={!changed || !nameOk || !emailOk}>{settings?.sec_user_agent_valid && !changed ? "Saved" : "Save"}</button>
        </div>
        {msg && <p className={msg.ok ? "ok small" : "error small"}>{msg.text}</p>}
      </div>
          </>)}
          {sec === "appearance" && (<>
      <div className="card setting">
        <h3>Appearance</h3>
        <div className="appearance">
          <div>
            <span className="muted small" id="theme-label">Theme</span>
            <div className="segmented" role="radiogroup" aria-labelledby="theme-label">
              {(["system", "light", "dark"] as const).map((t) => (
                <button key={t} className={theme === t ? "on" : ""} onClick={() => setTheme(t)} role="radio" aria-checked={theme === t}>
                  <Icon name={t === "dark" ? "moon" : t === "light" ? "sun" : "settings"} size={15} /> {t[0].toUpperCase() + t.slice(1)}
                </button>
              ))}
            </div>
          </div>
          <div>
            <span className="muted small" id="text-label">Text size</span>
            <div className="segmented" role="radiogroup" aria-labelledby="text-label">
              {TEXT_SCALES.map((v, i) => (
                <button key={v} className={Math.abs(textScale - v) < 0.01 ? "on" : ""} onClick={() => setTextScale(v)} role="radio"
                  aria-checked={Math.abs(textScale - v) < 0.01} aria-label={["Normal", "Large", "Larger", "Largest"][i]}>
                  <span style={{ fontSize: 12 + i * 2.5, fontWeight: 700 }}>A</span>
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="appearance">
          <div>
            <span className="muted small" id="glass-label">Glass</span>
            <div className="segmented" role="radiogroup" aria-labelledby="glass-label">
              {([["off", "Off"], ["frosted", "Frosted"], ["liquid", "Liquid"]] as const).map(([g, label]) => (
                <button key={g} className={glass === g ? "on" : ""} onClick={() => setGlass(g)} role="radio" aria-checked={glass === g}>{label}</button>
              ))}
            </div>
          </div>
        </div>
        <p className="muted small">{glass === "liquid" ? "Liquid floats the sidebar like macOS Tahoe's Liquid Glass; it looks best on macOS 26 or later."
          : glass === "frosted" ? "Frosted lets colour through the sidebar and the top bar while keeping cards solid and easy to read."
          : "Solid surfaces, no transparency."} If "Reduce transparency" is on in macOS Accessibility settings, glass is turned off.</p>
        <p className="muted small">Text size also works with {navigator.platform.includes("Mac") ? "⌘" : "Ctrl+"}+ and {navigator.platform.includes("Mac") ? "⌘" : "Ctrl+"}−.</p>
      </div>
          </>)}
          {sec === "models" && (<>
      <div className="card setting">
        <h3>Tone models</h3>
        <p className="muted">The AI model that scores management's tone. Every model runs on this Mac; nothing is sent anywhere.</p>
        <div className="kv"><span>Active model</span><b>{settings?.active_model ? (settings.active_model_name || settings.active_model) : "Word list only (no model)"}</b></div>
        <div className="kv"><span>On disk</span><b>{fmtBytes(storage?.sizes.models ?? 0)}</b></div>
        <div className="row" style={{ marginTop: 12 }}><button className="btn" onClick={goModels}><Icon name="models" size={15} /> Manage models</button></div>
      </div>
          </>)}
          {sec === "storage" && (<>
      <div className="card setting">
        <div className="card-head"><h3>Storage</h3><span className="muted small">{fmtBytes(total)} in total</span></div>
        <p className="muted">Filings, models and AI summaries are kept together in one folder. You can move it, for example to an external drive.</p>
        <div className="location">
          <Icon name="folder" />
          <code>{storage?.data_dir ?? settings?.data_dir}</code>
          <div className="row">
            <button className="btn ghost small" onClick={() => storage && revealFile(storage.data_dir)}>Show in Finder</button>
            <button className="btn small" onClick={changeLocation} disabled={!!busy}>Change…</button>
          </div>
        </div>
        {defaultDir && storage && storage.data_dir !== defaultDir && (
          <button className="link-btn small" onClick={resetLocation}>Move back to the standard location</button>
        )}
        {busy && <p className="muted small">{busy}</p>}
        <div className="usage">
          {rows.map((r) => (
            <div key={r.key} className="usage-row">
              <div><b>{r.label}</b><span className="muted small">{r.sub}</span></div>
              <div className="usage-bar"><div style={{ width: `${total ? Math.max(1, ((sizes?.[r.key] ?? 0) / total) * 100) : 0}%` }} /></div>
              <span className="size">{fmtBytes(sizes?.[r.key] ?? 0)}</span>
              <div className="usage-act">{r.action}</div>
            </div>
          ))}
        </div>
        {logFile && <p className="muted small">Engine log: <code>{logFile}</code></p>}
      </div>
          </>)}
          {sec === "ai" && <AISettings settings={settings} onSaved={onSaved} />}
          {sec === "data" && (<>
      <div className="card setting">
        <div className="card-head"><h3>Confirmed earnings dates</h3>
          {cal?.has_key ? <span className={`pill ${cal.error ? "warn" : "up"}`}>{cal.error ? "Needs attention" : "On"}</span> : <span className="pill">Off</span>}</div>
        <p className="muted">There's no official earnings calendar: the SEC doesn't publish future reporting dates. Without a key, EarningsPulse
          estimates each date from when the company reported a year earlier. With a free <b>Alpha Vantage</b> key it downloads their
          earnings calendar once a day (every scheduled US report for the next 3 months, in one request) and marks those dates
          <b> confirmed</b>.</p>
        <p className="muted small">The free key is for personal, non-commercial use under Alpha Vantage's terms and allows 25 requests a day;
          EarningsPulse uses one. The key is kept on this Mac only: not in settings backups or diagnostics, and sent only to alphavantage.co.</p>
        {cal?.has_key ? (
          <div className="col" style={{ gap: 8 }}>
            <span>Key {cal.key} · {cal.companies ? `${cal.companies.toLocaleString()} companies scheduled` : "not downloaded yet"}
              {cal.updated ? <span className="muted small"> · updated {new Date(cal.updated * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</span> : null}</span>
            {cal.error && <div className="callout"><Icon name="help" size={16} /> {cal.error}</div>}
            <div className="row">
              <button className="btn" onClick={refreshCalendar} disabled={avBusy}><Icon name="refresh" size={15} /> {avBusy ? "Updating…" : "Update now"}</button>
              <button className="btn ghost danger" onClick={() => saveAvKey("")} disabled={avBusy}><Icon name="trash" size={15} /> Remove key</button>
            </div>
          </div>
        ) : (
          <div className="col" style={{ gap: 8 }}>
            <div className="row">
              <input type="password" value={avKey} onChange={(e) => setAvKey(e.target.value)} placeholder="Paste your Alpha Vantage key" aria-label="Alpha Vantage key"
                autoComplete="off" spellCheck={false} style={{ flex: 1, padding: "9px 12px", borderRadius: 10, border: "1px solid var(--line)", background: "var(--card)" }}
                onKeyDown={(e) => { if (e.key === "Enter" && avKey.trim()) saveAvKey(avKey.trim()); }} />
              <button className="btn primary" onClick={() => saveAvKey(avKey.trim())} disabled={avBusy || !avKey.trim()}>{avBusy ? "Checking…" : "Connect"}</button>
            </div>
            <button className="link-btn" onClick={() => openExternal("https://www.alphavantage.co/support/#api-key")}>Get a free key from Alpha Vantage <Icon name="external" size={12} /></button>
          </div>
        )}
        {avMsg && <p className={avMsg.ok ? "ok small" : "error small"}>{avMsg.text}</p>}
      </div>
          </>)}
          {sec === "backup" && (<>
      <div className="card setting">
        <h3>Back up and restore</h3>
        <p className="muted">One small file with your portfolio, alerts, recent analyses and settings. Use it to move to a new Mac or to
          recover if something goes wrong. Downloaded filings and AI models are not included; they download again when needed.</p>
        <div className="row">
          <button className="btn" onClick={backupNow}><Icon name="download" size={15} /> Back up now</button>
          <button className="btn ghost" onClick={restore}><Icon name="refresh" size={15} /> Restore from a backup…</button>
          <input ref={restoreInput} type="file" accept=".zip,application/zip" hidden onChange={(e) => restoreFromInput(e.target.files?.[0])} />
        </div>
        {backupMsg && <p className={`small ${backupMsg.ok ? "ok" : "error"}`} role="status">{backupMsg.text}{" "}
          {backupMsg.path && <button className="link-btn inline" onClick={() => revealFile(backupMsg.path!)}>Show in Finder</button>}</p>}
      </div>
          </>)}
          {sec === "help" && (<>
      <div className="card setting">
        <h3>Help</h3>
        <div className="row wrap">
          <button className="btn ghost" onClick={startTour}><Icon name="spark" size={15} /> Take the tour again</button>
          <button className="btn ghost" onClick={copyDiagnostics}><Icon name="file" size={15} /> Copy diagnostics</button>
        </div>
        <p className="muted small">Something not working? <b>Copy diagnostics</b> collects the app version, your Mac's system version, storage use and
          recent errors, with your name and e-mail removed, so you can paste it into a message. Nothing is sent automatically.</p>
        {diagMsg && <p className="small ok" role="status">{diagMsg}</p>}
        {diag && <textarea className="diag" readOnly value={diag} aria-label="Diagnostics" onFocus={(e) => e.currentTarget.select()} />}
        <h4>Keyboard shortcuts</h4>
        <table className="shortcuts"><tbody>
          {SHORTCUTS.map(([k, v]) => <tr key={k}><td><kbd>{k}</kbd></td><td>{v}</td></tr>)}
        </tbody></table>
      </div>
          </>)}
          {sec === "updates" && (<>
      <div className="card setting">
        <div className="card-head"><h3>Version and updates</h3><span className="muted small">EarningsPulse {update?.current ?? settings?.version ?? ""}</span></div>
        {update?.newer ? (
          <div className="callout"><Icon name="download" size={16} />
            <div><b>Version {update.latest} is available</b>{update.published && <span className="muted"> (released {update.published})</span>}.
              Download it, open the .dmg and drag EarningsPulse to Applications to replace this version. Your data is kept.
              <div className="row" style={{ marginTop: 8 }}>
                <button className="btn primary small" onClick={() => openExternal(update.download_url || update.url || "")}>Download {update.latest}</button>
                {update.url && <button className="btn ghost small" onClick={() => openExternal(update.url!)}>What's new</button>}
              </div></div></div>
        ) : (
          <p className="muted small">{update?.error ? update.error : update?.latest ? "You have the latest version." : "The app checks for new versions when it starts."}</p>
        )}
        <div className="row" style={{ marginTop: 10 }}>
          <button className="btn ghost small" onClick={runUpdateCheck} disabled={checking}><Icon name="refresh" size={14} /> {checking ? "Checking…" : "Check now"}</button>
          <button className="btn ghost small" onClick={openWhatsNew}><Icon name="spark" size={14} /> What's new in this version</button>
        </div>
        {update?.newer && update.whatsnew && <div className="update-preview"><NotesView notes={update.whatsnew} compact /></div>}
      </div>
      {history.length > 0 && (
        <div className="card setting">
          <h3>Version history</h3>
          <VersionHistory all={history} onOpen={showMe} />
        </div>
      )}
      <div className="card setting">
        <h3>About</h3>
        <p className="muted small">EarningsPulse is a free, open-source hobby research tool. Automated text and ratio analysis of public
          SEC filings; not investment advice. Verify figures against the linked filings.</p>
        <button className="btn ghost" onClick={() => openExternal("https://github.com/zabriskieone/earnings-sentiment")}>
          <Icon name="external" size={14} /> Project on GitHub</button>
      </div>
          </>)}
        </div>
      </div>
    </div>
  );
}
