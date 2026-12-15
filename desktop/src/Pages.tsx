import { isWeb } from "./webstore";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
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
  ["Changes", "What management added to or removed from the report since last quarter and last year, sentence by sentence."],
  ["Health", "The 0-100 health score, its five pillars, the Piotroski F-Score, red-flag checks and every metric behind them."],
  ["Insiders", "Twelve months of share buys and sales by the company's own directors and officers, from Form 4 filings."],
  ["News", "The company's own SEC announcements (8-K filings), each with its tone."],
  ["Sources", "A link to every filing used, so any figure can be checked against the original."],
];

const GUIDE_FAQ: [string, string][] = [
  ["Is this investment advice?", "No. EarningsPulse summarises what companies file with the SEC so you can read them faster. It does not tell you to buy or sell anything."],
  ["Where do the numbers come from?", "From the company's own 10-Q and 10-K filings on SEC EDGAR. The Sources tab links to every filing used, so any figure can be checked against the original."],
  ["Why can a figure differ from what the news reports?", "News often quotes \"adjusted\" figures that companies choose themselves. EarningsPulse uses the reported (GAAP) figures from the filing, so the two can differ."],
  ["How is the tone score worked out?", "A language model trained on financial text reads each sentence of the results and scores it from cautious to upbeat. The tone index averages those scores; the Sentiment tab shows the sentences behind it."],
  ["Why does a company say \"Not analysed\"?", "It has not been read yet. Open it once and EarningsPulse fetches its filings and builds the analysis; after that it opens quickly."],
  ["How often does it check for new results?", "Every 30 minutes while EarningsPulse is open, for the companies you follow. Results usually arrive 4–6 weeks after a quarter ends."],
];

type GuideSec = "start" | "dash" | "charts" | "gloss" | "faq";
const GUIDE_SECS: [GuideSec, string][] = [["start", "Start here"], ["dash", "The dashboard"], ["charts", "Charts"], ["gloss", "Glossary"], ["faq", "FAQ"]];

// small illustrations for the chart gallery (not company data)
const MINI_KIND: Record<string, string> = {
  revenue: "bars", cash: "bars", balance: "stack", growth: "line", margins: "lines", tone: "line", lm_mdna: "lines",
  risk_length: "line", health: "line", tone_sources: "hbars", changes: "stack", gauge: "gauge", pillars: "hbars",
  fscore: "dots", redflags: "flags", insiders: "pm",
};
function GuideMini({ k }: { k: string }) {
  const kind = MINI_KIND[k] ?? "line";
  const soft = "rgba(var(--accent-rgb), 0.45)";
  let body: ReactNode;
  if (kind === "bars") body = [28, 36, 32, 44, 40, 52, 48, 62].map((h, i) => <rect key={i} x={14 + i * 24} y={64 - h} width={14} height={h} rx={3} fill={i === 7 ? "var(--accent)" : soft} />);
  else if (kind === "stack") body = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => <g key={i}><rect x={14 + i * 24} y={24 - i} width={14} height={20 + i} rx={3} fill="var(--accent)" opacity={0.85} /><rect x={14 + i * 24} y={46} width={14} height={16} rx={3} fill="var(--pink)" opacity={0.7} /></g>);
  else if (kind === "line") body = <><path d="M12 46 L40 40 L68 44 L96 30 L124 34 L152 22 L196 16" fill="none" stroke="var(--accent)" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round" /><circle cx={196} cy={16} r={4} fill="var(--pink)" /></>;
  else if (kind === "lines") body = <><path d="M12 18 L60 16 L108 20 L156 14 L200 12" fill="none" stroke="var(--accent)" strokeWidth={3} /><path d="M12 36 L60 34 L108 38 L156 30 L200 28" fill="none" stroke="var(--pink)" strokeWidth={3} /><path d="M12 54 L60 52 L108 56 L156 48 L200 46" fill="none" stroke="var(--muted)" strokeWidth={3} /></>;
  else if (kind === "hbars") body = [150, 120, 170, 90, 130].map((w, i) => <rect key={i} x={14} y={8 + i * 12} width={w} height={7} rx={3.5} fill={i === 2 ? "var(--pink)" : "var(--accent)"} opacity={i === 2 ? 1 : 0.75} />);
  else if (kind === "gauge") body = <><path d="M60 60 A46 46 0 0 1 152 60" fill="none" stroke="var(--line)" strokeWidth={12} strokeLinecap="round" /><path d="M60 60 A46 46 0 0 1 140 30" fill="none" stroke="var(--accent)" strokeWidth={12} strokeLinecap="round" /></>;
  else if (kind === "dots") body = [0, 1, 2, 3, 4, 5, 6, 7, 8].map((i) => <circle key={i} cx={22 + i * 21} cy={36} r={7.5} fill={i < 7 ? "var(--accent)" : "var(--line)"} />);
  else if (kind === "flags") body = ["M-Score", "Z″", "Accruals"].map((t, i) => <g key={t}><rect x={10 + i * 68} y={22} width={60} height={26} rx={13} fill="rgba(var(--accent-rgb), 0.16)" /><text x={40 + i * 68} y={39.5} textAnchor="middle" fontSize={11} fontWeight={700} fill="var(--accent)">{t}</text></g>);
  else body = <>{[14, -8, 22, -4, 10, -16, 6, 18].map((v, i) => <rect key={i} x={14 + i * 24} y={v > 0 ? 36 - v : 36} width={14} height={Math.abs(v)} rx={3} fill={v > 0 ? "var(--accent)" : "var(--pink)"} />)}<line x1={8} x2={206} y1={36} y2={36} stroke="var(--line)" /></>;
  const keep = kind === "gauge" || kind === "dots" || kind === "flags";
  return <svg className="gd-mini" viewBox="0 0 214 70" preserveAspectRatio={keep ? "xMidYMid meet" : "none"} aria-hidden="true">{body}</svg>;
}

function Scale({ title, stops, at, ends, note }: { title: string; stops: string; at: number; ends: string[]; note: string }) {
  return (
    <div className="card gd-scale">
      <b>{title}</b>
      <div className="gd-track" style={{ background: stops }}><i style={{ left: `${at}%` }} /></div>
      <div className="gd-ends">{ends.map((e) => <span key={e}>{e}</span>)}</div>
      <p className="muted small">{note}</p>
    </div>
  );
}

export function GuidePage({ guide, target, clearTarget }: { guide: Guide | null; target: string | null; clearTarget: () => void }) {
  const [q, setQ] = useState("");
  const [sec, setSec] = useState<GuideSec>("start");
  const [grp, setGrp] = useState("all");
  const [sel, setSel] = useState("tone");
  const [letter, setLetter] = useState<string | null>(null);
  const tabsRef = useRef<HTMLDivElement>(null);
  const detRef = useRef<HTMLDivElement>(null);

  const show = (s: GuideSec) => {
    setSec(s); setQ("");
    window.setTimeout(() => tabsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 20);
  };
  const pick = (k: string) => {
    setSel(k); setSec("charts"); setQ("");
    window.setTimeout(() => detRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 40);
  };

  // jump to a chart or section requested from elsewhere (e.g. "Open in Guide")
  useEffect(() => {
    if (!target || !guide) return;
    if (guide.charts[target]) { setGrp("all"); pick(target); } else show("start");
    clearTarget();
  }, [target, guide, clearTarget]);

  const ql = q.trim().toLowerCase();
  const allTerms = useMemo(() => Object.entries(guide?.glossary ?? {})
    .sort(([a], [b]) => a.localeCompare(b, undefined, { sensitivity: "base" })), [guide]);
  const L = (t: string) => (/[a-z]/i.test(t[0]) ? t[0].toUpperCase() : "#");

  if (!guide) return <div className="page"><p className="muted">Loading…</p></div>;
  const groupOf = (k: string) => CHART_GROUPS.find((g) => g.keys.includes(k));
  const chartCard = (k: string) => {
    const c = guide.charts[k];
    if (!c) return null;
    return (
      <button key={k} className={`gd-card${sel === k && sec === "charts" && !ql ? " on" : ""}`} onClick={() => pick(k)}>
        <GuideMini k={k} />
        <em>{groupOf(k)?.title.replace(" charts", "")}</em>
        <b>{c.title}</b>
        <span>{c.what}</span>
      </button>
    );
  };
  const termCards = (list: [string, string][]) => (
    <div className="gd-terms">{list.map(([t, d]) => <div key={t} id={`t-${t}`} className="card gd-term"><b>{t}</b><p>{d}</p></div>)}</div>
  );

  let body: ReactNode;
  if (ql) {
    const charts = Object.keys(guide.charts).filter((k) => { const c = guide.charts[k]; return [c.title, c.what, c.read, c.good, ...(c.terms || [])].join(" ").toLowerCase().includes(ql); });
    const terms = allTerms.filter(([t, d]) => (t + " " + d).toLowerCase().includes(ql));
    body = (
      <>
        <div className="gd-sec-t"><h3>Results for “{q.trim()}”</h3><span className="muted small">{charts.length} charts · {terms.length} terms</span></div>
        {charts.length > 0 && <div className="gd-cards">{charts.map(chartCard)}</div>}
        {terms.length > 0 && <><div className="gd-sec-t"><h3>Terms</h3></div>{termCards(terms)}</>}
        {!charts.length && !terms.length && <p className="muted">Nothing matches. Try a shorter word, such as “margin” or “cash”.</p>}
      </>
    );
  } else if (sec === "start") {
    body = (
      <>
        <div className="gd-paths">
          {([["The numbers", "What the company sold, what it kept and the cash it made. Compare with the same quarter last year: many businesses are seasonal.", "revenue", "revenue"],
            ["The words", "How upbeat or cautious management sounds. A change in tone can come before a change in the numbers.", "tone", "tone"],
            ["The health", "A 0–100 health score and the 0–9 F-Score sum up financial strength and whether it is improving.", "gauge", "gauge"],
            ["The verdict", "Every signal in plain English, counted into one overall direction. Every figure links to its filing.", "fscore", "dash"]] as const).map(([t, d, k, go]) => (
            <button key={t} className="card gd-path" onClick={() => (go === "dash" ? show("dash") : pick(go))}>
              <GuideMini k={k} /><b>{t}</b><span>{d}</span>
            </button>
          ))}
        </div>
        <div className="gd-sec-t"><h3>Quick reference</h3><span className="muted small">The three scores you'll see most</span></div>
        <div className="gd-scales">
          <Scale title="Tone index" stops="linear-gradient(90deg, var(--neg), var(--neu), var(--accent-2))" at={64}
            ends={["−1 cautious", "0", "+1 upbeat"]} note="Watch the change between quarters more than the level." />
          <Scale title="Health score" stops="linear-gradient(90deg, var(--neg) 0 40%, var(--amber) 40% 55%, var(--accent-2) 55% 75%, var(--pos) 75%)" at={74}
            ends={["0 weak", "40", "55", "75", "100 strong"]} note="0–39 weak · 40–54 mixed · 55–74 healthy · 75+ strong." />
          <Scale title="Piotroski F-Score" stops="linear-gradient(90deg, var(--neg) 0 40%, var(--amber) 40% 70%, var(--pos) 70%)" at={78}
            ends={["0", "3", "6", "9"]} note="Nine yes-or-no tests of improving finances. 0–3 weak · 4–6 average · 7–9 strong." />
        </div>
      </>
    );
  } else if (sec === "dash") {
    body = (
      <>
        <div className="gd-sec-t"><h3>The tabs on a company page</h3><span className="muted small">{TABS_EXPLAINED.length} views of one company</span></div>
        {termCards(TABS_EXPLAINED)}
        <div className="gd-sec-t"><h3>The numbers at the top</h3><span className="muted small">{Object.keys(guide.kpi_help).length} figures</span></div>
        {termCards(Object.entries(guide.kpi_help))}
      </>
    );
  } else if (sec === "charts") {
    const keys = CHART_GROUPS.filter((g) => grp === "all" || g.id === grp).flatMap((g) => g.keys).filter((k) => guide.charts[k]);
    const c = guide.charts[sel];
    body = (
      <>
        <div className="gd-chips" role="group" aria-label="Chart group">
          {[["all", "All", Object.keys(guide.charts).length] as const, ...CHART_GROUPS.map((g) => [g.id, g.title.replace(" charts", ""), g.keys.length] as const)].map(([id, t, n]) => (
            <button key={id} className={grp === id ? "on" : ""} aria-pressed={grp === id} onClick={() => setGrp(id)}>{t} <span>{n}</span></button>
          ))}
        </div>
        <div className="gd-charts">
          {c && (
            <div ref={detRef} id={`g-${sel}`} className="card gd-detail">
              <b className="gd-detail-t">{c.title}</b>
              <GuideMini k={sel} />
              <div><h5>What it shows</h5><p>{c.what}</p></div>
              <div><h5>How to read it</h5><p>{c.read}</p></div>
              <div><h5>What good looks like</h5><p>{c.good}</p></div>
              {c.terms && c.terms.length > 0 && (
                <div><h5>Terms</h5><div className="gd-tchips">
                  {c.terms.map((t) => <button key={t} title={guide.glossary[t]} onClick={() => { setLetter(L(t)); setSec("gloss"); window.setTimeout(() => document.getElementById(`t-${t}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 40); }}>{t}</button>)}
                </div></div>
              )}
            </div>
          )}
          <div className="gd-cards">{keys.map(chartCard)}</div>
        </div>
      </>
    );
  } else if (sec === "gloss") {
    const have = new Set(allTerms.map(([t]) => L(t)));
    const list = letter ? allTerms.filter(([t]) => L(t) === letter) : allTerms;
    body = (
      <>
        <div className="gd-sec-t"><h3>Glossary</h3><span className="muted small">{allTerms.length} terms</span></div>
        <div className="gd-az" role="group" aria-label="Letter">
          <button className={!letter ? "on all" : "all"} onClick={() => setLetter(null)}>All</button>
          {"ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").map((c) => <button key={c} className={letter === c ? "on" : ""} disabled={!have.has(c)} onClick={() => setLetter(c)}>{c}</button>)}
        </div>
        {termCards(list)}
      </>
    );
  } else {
    body = (
      <>
        <div className="gd-sec-t"><h3>Frequently asked</h3></div>
        <div className="gd-faq">{GUIDE_FAQ.map(([qq, a], i) => <details key={qq} className="card" open={i === 0}><summary>{qq}</summary><p>{a}</p></details>)}</div>
      </>
    );
  }

  return (
    <div className="page guide-page gd">
      <header className="gd-hero" data-tauri-drag-region>
        <svg className="gd-hero-line" viewBox="0 0 600 140" fill="none" aria-hidden="true"><path d="M0 90 H180 L215 30 L260 125 L300 55 L330 90 H600" stroke="#fff" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" /></svg>
        <span className="gd-kicker" data-tauri-drag-region>Guide</span>
        <h1 data-tauri-drag-region>Read any company in five minutes.</h1>
        <p data-tauri-drag-region>What every number, chart and word on a company page means, in plain English, with what good looks like.</p>
        <label className="gd-search"><Icon name="search" size={17} />
          <input placeholder="Search charts and terms, e.g. margin" aria-label="Search the guide" value={q} onChange={(e) => setQ(e.target.value)} />
          {q && <button className="gd-clear" aria-label="Clear search" onClick={() => setQ("")}>×</button>}
        </label>
      </header>
      <div className="gd-tabs" role="tablist" aria-label="Guide sections" ref={tabsRef}>
        {GUIDE_SECS.map(([id, t]) => <button key={id} role="tab" aria-selected={!ql && sec === id} className={!ql && sec === id ? "on" : ""} onClick={() => show(id)}>{t}</button>)}
      </div>
      <div className="gd-body">{body}</div>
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
