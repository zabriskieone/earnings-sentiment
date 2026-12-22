import { useCallback, useEffect, useId, useMemo, useState } from "react";
import {
  ALERT_KIND_LABEL, alertText, alertTitle, api, openExternal, shortDate, shortName, whenOfDay,
  type Alert, type AlertKind, type Company, type JustFiled, type LeadersResponse, type NewsResponse,
  type Settings, type TodayCompany, type TodayResponse, type WeekDay,
} from "./api";
import { CompanyLogo, Icon } from "./components";
import { WeekBrief } from "./AI";
import { FIRST_RUN, isWeb } from "./webstore";

// v0.8 "front door": Today, Discover, Alerts, the News tab and the first-run Welcome.

type Open = (c: { ticker: string; name: string }, jobId?: string | null, tab?: string) => void;

const PULSE = "M0 40 H70 L84 40 L96 12 L112 70 L126 22 L138 48 L150 40 H230 L242 30 L254 40 H350";
const sgn = (v: number, d = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d);
const pct = (v: number) => (v > 0 ? "+" : v < 0 ? "−" : "") + (Math.abs(v) * 100).toFixed(Math.abs(v) >= 1 ? 0 : 1) + "%";
const dirOf = (v?: string | null) => (v?.startsWith("Improving") ? "up" : v?.startsWith("Deteriorating") ? "down" : v ? "flat" : "");

// A heartbeat line that fills its width: it draws in once, then a bright pulse sweeps along it, left to right, forever.
// (Clip and mask in the SVG's own units, so it stays seamless however wide the line is stretched.)
function Pulse({ height = 34 }: { height?: number }) {
  const id = useId().replace(/:/g, "");
  const still = typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const line = (extra: Record<string, string> = {}) => (
    <path d={PULSE} fill="none" stroke="currentColor" strokeWidth="2.5" vectorEffect="non-scaling-stroke" strokeLinecap="round" strokeLinejoin="round" {...extra} />
  );
  return (
    <svg className="pulse-line" viewBox="0 0 350 85" preserveAspectRatio="none" aria-hidden style={{ height }}>
      <defs>
        <clipPath id={`${id}c`}>
          <rect x="-2" y="0" height="85" width={still ? 354 : 0}>{!still && <animate attributeName="width" from="0" to="354" dur="1.4s" fill="freeze" calcMode="spline" keySplines="0.3 0 0.2 1" keyTimes="0;1" />}</rect>
        </clipPath>
        <linearGradient id={`${id}g`} gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="150" y2="0">
          <stop offset="0" stopColor="#fff" stopOpacity="0" /><stop offset="0.7" stopColor="#fff" stopOpacity="1" /><stop offset="0.85" stopColor="#fff" stopOpacity="1" /><stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
        <mask id={`${id}m`} maskUnits="userSpaceOnUse" x="-160" y="0" width="680" height="85">
          <rect y="0" width="150" height="85" fill={`url(#${id}g)`} x="-160">
            <animate attributeName="x" values="-160;350" dur="2.6s" begin="1.2s" repeatCount="indefinite" />
          </rect>
        </mask>
      </defs>
      <g clipPath={`url(#${id}c)`}>
        {line({ opacity: still ? "1" : "0.38" })}
        {!still && line({ mask: `url(#${id}m)`, strokeWidth: "3" })}
      </g>
    </svg>
  );
}

function longDate(iso: string): string {
  return new Date(iso + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
}

function daysFrom(iso: string): number {
  const d = new Date(iso.slice(0, 10) + "T12:00:00").getTime();
  const t = new Date(); t.setHours(12, 0, 0, 0);
  return Math.round((d - t.getTime()) / 86400000);
}

function when(iso: string): string {
  const n = daysFrom(iso);
  if (n === 0) return "today";
  if (n === 1) return "tomorrow";
  if (n === -1) return "yesterday";
  if (n > 1 && n < 7) return `in ${n} days`;
  if (n >= 7 && n < 63) return `in ${Math.round(n / 7)} weeks`;
  if (n >= 63) return `in ${Math.round(n / 30.4)} months`;
  if (n < -1 && n > -14) return `${-n} days ago`;
  return shortDate(iso);
}

function OverallPill({ verdict }: { verdict: string | null }) {
  if (!verdict) return <span className="pill">Not analysed</span>;
  const d = dirOf(verdict);
  return <span className={`pill ${d === "up" ? "up" : d === "down" ? "down" : ""}`}>{verdict}</span>;
}

// ---------------------------------------------------------------- Today
export function TodayPage({ open, goDiscover, goPortfolio, goAlerts, goSettings, version, secOk }: {
  open: Open; goDiscover: () => void; goPortfolio: () => void; goAlerts: () => void; goSettings: () => void; version: number; secOk: boolean;
}) {
  const [d, setD] = useState<TodayResponse | null>(null);
  const [err, setErr] = useState("");
  const [checking, setChecking] = useState(false);
  const load = useCallback(() => api<TodayResponse>("/api/today").then((x) => { setD(x); setErr(""); }).catch((e) => setErr(String(e.message || e))), []);
  useEffect(() => { load(); }, [load, version]);
  const check = async () => {
    setChecking(true);
    try { await api("/api/watchlist/check", { method: "POST" }); await load(); } catch { /* shown by Portfolio */ } finally { setChecking(false); }
  };

  if (!d) return <div className="page front"><p className="muted">{err || "Loading…"}</p></div>;
  const p = d.pulse;
  if (!d.companies.length) {
    return (
      <div className="page front">
        <span className="kicker muted-k">{longDate(d.date)}</span>
        <h1 className="display">Follow a few companies to fill this page.</h1>
        <p className="lede">Today summarises the companies you follow: how they're doing, who reports next, and what they've announced.</p>
        <div className="row wrap" style={{ marginTop: 18 }}>
          <button className="btn primary" onClick={goDiscover}><Icon name="compass" size={15} /> Find companies in Discover</button>
          <button className="btn" onClick={goPortfolio}><Icon name="star" size={15} /> Add from Portfolio</button>
        </div>
      </div>
    );
  }
  const latest = d.latest;
  return (
    <div className="page front">
      <div className="front-head">
        <div>
          <span className="kicker muted-k">{longDate(d.date)}</span>
          <h1 className="display">{d.headline ?? "Your companies haven't been analysed yet."}</h1>
          <p className="lede">{d.headline ? d.lede : `They're being analysed in the background now, ${FIRST_RUN} each the first time. This page fills in as each one finishes.`}</p>
        </div>
        <button className="btn" onClick={check} disabled={checking || !secOk}><Icon name="refresh" size={15} /> {checking ? "Checking…" : "Check filings"}</button>
      </div>
      {!secOk && <div className="callout"><Icon name="mail" size={16} /> Add your name and e-mail in <button className="link-btn" onClick={goSettings}>Settings</button> so EarningsPulse can check the SEC for you.</div>}

      <div className="front-hero">
        <div className="pulse-card">
          <span className="kicker">Watchlist pulse</span>
          <div className="pulse-num"><b>{p.average_health ?? "–"}</b><span>average health</span></div>
          <Pulse />
          <div className="chips">
            {p.improving > 0 && <span className="chip-d up">▲ {p.improving} improving</span>}
            {p.steady > 0 && <span className="chip-d">● {p.steady} steady</span>}
            {p.worse > 0 && <span className="chip-d down">▼ {p.worse} getting worse</span>}
            {p.red_flags > 0 && <span className="chip-d warn">{p.red_flags} red flag{p.red_flags > 1 ? "s" : ""}</span>}
          </div>
        </div>
        {latest ? (
          <button className="card latest-card" onClick={() => open(latest)}>
            <div className="row">
              <CompanyLogo ticker={latest.ticker} size={30} />
              <span className="muted small"><b className="ink">{latest.name_short}</b> · {latest.form} filed {latest.filed ? shortDate(latest.filed) : ""} · {latest.latest}</span>
              <span className="pill warn" style={{ marginLeft: "auto" }}>Latest</span>
            </div>
            <p className="verdict-line">{latest.sentence ? `“${latest.sentence}”` : latest.verdict}</p>
            <div className="row wrap">
              <OverallPill verdict={latest.verdict} />
              {latest.tone != null && <span className="pill accent">Tone {sgn(latest.tone)}</span>}
              {(latest.red_flags ?? 0) > 0 && <span className="pill down">{latest.red_flags} red flag{latest.red_flags! > 1 ? "s" : ""}</span>}
              <span className="link-btn" style={{ marginLeft: "auto" }}>Read the full analysis →</span>
            </div>
          </button>
        ) : <div className="card latest-card"><p className="muted">No analysis yet.</p></div>}
      </div>

      <WeekBrief version={version} />

      <div className="front-grid">
        <section>
          <div className="sec-head"><h2>Your companies</h2><button className="link-btn" onClick={goPortfolio}>Open Portfolio</button></div>
          <div className="card flush x-scroll">
            <table className="table front-table">
              <thead><tr><th>Company</th><th>Overall</th><th className="health">Health</th><th className="num">Tone</th><th>Flags</th></tr></thead>
              <tbody>{d.companies.map((c) => <CompanyRow key={c.ticker} c={c} open={open} />)}</tbody>
            </table>
          </div>
        </section>
        <aside className="front-side">
          <section>
            <div className="sec-head"><h2>Reporting soon</h2><button className="link-btn" onClick={goDiscover}>This week</button></div>
            <div className="card list-card">
              {d.soon.length === 0 ? <p className="muted small">No dates yet. They appear once the SEC filing history has loaded.</p> :
                d.soon.map((s) => (
                  <button key={s.ticker} className="list-row" onClick={() => open(s)}
                    title={s.confidence === "confirmed" ? `Scheduled date from ${s.source ?? "the earnings calendar"}` : `Estimated from the ${s.basis} on ${s.from}, a year earlier`}>
                    <CompanyLogo ticker={s.ticker} size={30} />
                    <span className="grow"><b>{s.name}</b><span className="muted small">{shortDate(s.date, true)} · {when(s.date)}{whenOfDay(s.time) ? ` · ${whenOfDay(s.time)}` : ""}</span></span>
                    {s.confidence === "confirmed" ? <span className="pill up">confirmed</span> : <span className="pill">expected</span>}
                  </button>
                ))}
            </div>
          </section>
          <section>
            <div className="sec-head"><h2>Company news</h2><button className="link-btn" onClick={goAlerts}>Alerts</button></div>
            <div className="card list-card">
              {d.news.length === 0 ? <p className="muted small">No announcements in the last 45 days.</p> :
                d.news.map((n) => (
                  <button key={n.accession} className="list-row" onClick={() => open(n, null, "News")}>
                    <CompanyLogo ticker={n.ticker} size={30} />
                    <span className="grow"><b>{n.headline || n.title}</b><span className="muted small">{n.name} · {n.headline ? n.title + " · " : ""}{shortDate(n.date)}</span></span>
                    {n.important && <span className="pill warn">Important</span>}
                  </button>
                ))}
            </div>
          </section>
        </aside>
      </div>
      <p className="muted small">"Reporting soon" dates marked confirmed come from your earnings calendar (Settings → Data sources); the others are estimates from each company's own filing calendar a year earlier. News comes from the 8-K reports companies must file with the SEC within four business days of major events.</p>
    </div>
  );
}

function CompanyRow({ c, open }: { c: TodayCompany; open: Open }) {
  return (
    <tr className="click" onClick={() => open(c)} tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") open(c); }}>
      <td><span className="row"><CompanyLogo ticker={c.ticker} size={30} /><span className="col"><b>{c.name_short}</b><span className="muted small">{c.ticker}</span></span></span></td>
      <td><OverallPill verdict={c.verdict} /></td>
      <td className="health">{c.health == null ? "–" : (
        <span className="hcell"><b>{Math.round(c.health)}</b><span className="mini-bar"><span style={{ width: `${c.health}%` }} /></span>
          <small className={c.health_change == null ? "" : c.health_change >= 0 ? "up" : "down"}>{c.health_change == null ? "" : `${c.health_change >= 0 ? "+" : "−"}${Math.abs(Math.round(c.health_change))}`}</small></span>)}</td>
      <td className="num">{c.tone == null ? "–" : <>{sgn(c.tone)} {c.tone_change != null && <span className={`delta ${c.tone_change >= 0 ? "up" : "down"}`}>{sgn(c.tone_change)}</span>}</>}</td>
      <td>{(c.red_flags ?? 0) > 0 ? <span className="pill down"><Icon name="flag" size={11} /> {c.red_flags}</span> : c.red_flags === 0 ? <span className="muted small">None</span> : <span className="muted small">–</span>}</td>
    </tr>
  );
}

// ---------------------------------------------------------------- Discover
const METRICS: { id: LeadersResponse["metric"]; label: string }[] = [
  { id: "growth", label: "Growth" }, { id: "margin", label: "Margins" }, { id: "profit", label: "Profit" },
];

export function DiscoverPage({ open, watched, toggleWatch, secOk, goSettings }: {
  open: Open; watched: Set<string>; toggleWatch: (t: string) => Promise<void>; secOk: boolean; goSettings: () => void;
}) {
  const [universe, setUniverse] = useState<"large" | "all">("large");
  const [metric, setMetric] = useState<LeadersResponse["metric"]>("growth");
  const [leaders, setLeaders] = useState<LeadersResponse | null>(null);
  const [filed, setFiled] = useState<JustFiled[] | null>(null);
  const [week, setWeek] = useState<WeekDay[] | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!secOk) return;
    setLeaders(null); setErr("");
    api<LeadersResponse>(`/api/discover/leaders?metric=${metric}&universe=${universe}&limit=20`).then(setLeaders).catch((e) => setErr(String(e.message || e)));
  }, [metric, universe, secOk]);
  useEffect(() => {
    if (!secOk) return;
    setFiled(null); setWeek(null);
    api<JustFiled[]>(`/api/discover/just-filed?universe=${universe}`).then(setFiled).catch(() => setFiled([]));
    api<WeekDay[]>(`/api/discover/week?universe=${universe}`).then((w) => {
      setWeek(w);
      const today = new Date().toISOString().slice(0, 10);
      setDay((w.find((x) => x.date >= today && x.companies.length) ?? w.find((x) => x.companies.length) ?? w[0])?.date ?? null);
    }).catch(() => setWeek([]));
  }, [universe, secOk]);

  const fmt = (v: number) => (metric === "margin" ? `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(1)} pts` : pct(v));
  const selected = week?.find((w) => w.date === day);
  return (
    <div className="page front">
      <div className="front-head">
        <div>
          <span className="kicker">Discover</span>
          <h1 className="display">Find companies worth a closer look.</h1>
          <p className="lede">Rankings across every company that files with the SEC, from the figures in their own reports.</p>
        </div>
        <div className="segmented" role="group" aria-label="Which companies">
          <button className={universe === "large" ? "on" : ""} onClick={() => setUniverse("large")} title="The 500 companies with the most revenue last quarter">Large companies</button>
          <button className={universe === "all" ? "on" : ""} onClick={() => setUniverse("all")} title="Every company with at least $50M quarterly revenue a year ago">All companies</button>
        </div>
      </div>
      {!secOk && <div className="callout"><Icon name="mail" size={16} /> Add your name and e-mail in <button className="link-btn" onClick={goSettings}>Settings</button> first; the SEC asks every app to identify itself.</div>}

      <div className="front-grid">
        <section>
          <div className="sec-head"><h2>Leaders this quarter</h2>
            <div className="segmented compact" role="group" aria-label="Ranking">
              {METRICS.map((m) => <button key={m.id} className={metric === m.id ? "on" : ""} onClick={() => setMetric(m.id)}>{m.label}</button>)}
            </div>
          </div>
          <div className="card list-card">
            {leaders && <p className="muted small rank-note">{leaders.label}: {leaders.period} vs {leaders.compared_with} · {leaders.companies_ranked.toLocaleString()} {universe === "large" ? "large companies" : "companies"} ranked</p>}
            {err && <p className="error small">{err}</p>}
            {!leaders && !err && secOk && <p className="muted small">Loading the SEC's figures for every company… (a few seconds the first time each day)</p>}
            {leaders?.items.map((r) => (
              <div key={r.cik} className="list-row">
                <b className="rank">{r.rank}</b>
                <button className="row plain fill" onClick={() => open(r)}>
                  <CompanyLogo ticker={r.ticker} size={30} />
                  <span className="grow"><b>{shortName(r.name)}</b><span className="muted small">{r.ticker}{r.revenue ? ` · revenue $${(r.revenue / 1e9).toFixed(r.revenue >= 1e10 ? 0 : 1)}B a quarter` : ""}</span></span>
                </button>
                <span className={`pill ${r.value >= 0 ? "up" : "down"}`}>{fmt(r.value)}</span>
                <button className={`btn small${watched.has(r.ticker) ? " on" : ""}`} onClick={() => toggleWatch(r.ticker).catch(() => {})}>
                  {watched.has(r.ticker) ? <><Icon name="check" size={13} /> Following</> : <><Icon name="plus" size={13} /> Follow</>}
                </button>
              </div>
            ))}
          </div>
        </section>

        <aside className="front-side">
          <section>
            <div className="sec-head"><h2>Expected this week</h2></div>
            <div className="week">
              {(week ?? []).map((w) => (
                <button key={w.date} className={`day${w.date === day ? " on" : ""}`} onClick={() => setDay(w.date)}>
                  <span className="muted small">{w.weekday}</span><b>{new Date(w.date + "T12:00:00").getDate()}</b>
                  <span className="muted small">{w.companies.length || "–"}</span>
                </button>
              ))}
            </div>
            <div className="card list-card">
              {!week && secOk && <p className="muted small">Loading…</p>}
              {selected && (selected.companies.length === 0 ? <p className="muted small">No {universe === "large" ? "large companies" : "companies"} reported on this day last year.</p> :
                selected.companies.slice(0, 12).map((c) => (
                  <button key={c.ticker} className="list-row" onClick={() => open(c)} title={c.confirmed ? "Scheduled date from your earnings calendar" : `Filed its ${c.form} on ${c.last_year}, a year earlier`}>
                    <CompanyLogo ticker={c.ticker} size={30} />
                    <span className="grow"><b>{shortName(c.name)}</b><span className="muted small">{c.ticker} · {c.confirmed ? (whenOfDay(c.time) || "confirmed") : `last year ${shortDate(c.last_year!)}`}</span></span>
                    {c.confirmed && <span className="pill up">confirmed</span>}
                  </button>
                )))}
              <p className="muted small">{selected?.confirmed ? "Confirmed dates from your earnings calendar (Settings → Data sources)."
                : "Estimated: companies that filed a quarterly or annual report on the same weekday a year ago. Add a free earnings-calendar key in Settings → Data sources for confirmed dates."}</p>
            </div>
          </section>
          <section>
            <div className="sec-head"><h2>Just filed</h2><span className="muted small">live from SEC</span></div>
            <div className="card list-card">
              {!filed && secOk && <p className="muted small">Loading…</p>}
              {filed?.length === 0 && <p className="muted small">Nothing from {universe === "large" ? "large companies" : "companies"} in the latest SEC feed.</p>}
              {filed?.slice(0, 10).map((f) => (
                <div key={(f.url ?? "") + f.kind} className="list-row">
                  {f.ticker ? <CompanyLogo ticker={f.ticker} size={30} /> : <span className="logo-tile monogram" style={{ width: 30, height: 30 }} />}
                  <span className="grow"><b>{shortName(f.name)}</b><span className="muted small">{f.kind} · {f.time ? when(f.time) : ""}</span></span>
                  {f.ticker && <button className="btn small" onClick={() => open({ ticker: f.ticker!, name: f.name })}>Analyse</button>}
                </div>
              ))}
            </div>
          </section>
        </aside>
      </div>
      <p className="muted small">Large companies are the 500 with the most revenue last quarter (S&amp;P 500 membership is S&amp;P's own data, so we use a size rule anyone can check). Rankings use each company's reported figures for the calendar quarter, via the SEC's free XBRL "frames" data.</p>
    </div>
  );
}

// ---------------------------------------------------------------- Alerts
const KINDS: (AlertKind | "all")[] = ["all", "results", "report", "flag", "news"];

export function AlertsPage({ alerts, reload, open, settings, onSettings }: {
  alerts: Alert[]; reload: () => Promise<void>; open: Open; settings: Settings | null; onSettings: (s: Settings) => void;
}) {
  const [filter, setFilter] = useState<AlertKind | "all">("all");
  const list = useMemo(() => alerts.filter((a) => filter === "all" || a.kind === filter), [alerts, filter]);
  const [sel, setSel] = useState<string | null>(null);
  const a = list.find((x) => x.id === sel) ?? list[0];
  useEffect(() => {
    if (a && !a.read) api("/api/alerts/read", { method: "POST", body: JSON.stringify({ id: a.id }) }).then(reload).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a?.id]);
  const kinds = settings?.alert_kinds ?? ["results", "report", "flag", "news"];
  const toggleKind = async (k: AlertKind) => {
    const next = kinds.includes(k) ? kinds.filter((x) => x !== k) : [...kinds, k];
    try { onSettings(await api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ alert_kinds: next }) })); } catch { /* unchanged */ }
  };
  return (
    <div className="page front alerts-page">
      <div className="front-head">
        <div><span className="kicker">Alerts</span><h1 className="display">Inbox</h1>
          <p className="lede">New results, reports, red flags and announcements from the companies you follow.</p></div>
        <div className="row">
          {alerts.some((x) => !x.read) && <button className="btn" onClick={() => api("/api/alerts/read", { method: "POST", body: "{}" }).then(reload)}>Mark all read</button>}
        </div>
      </div>
      <div className="segmented compact" role="group" aria-label="Show">
        {KINDS.map((k) => <button key={k} className={filter === k ? "on" : ""} onClick={() => setFilter(k)}>
          {k === "all" ? "All" : ALERT_KIND_LABEL[k]} <span className="muted small">{k === "all" ? alerts.length : alerts.filter((x) => x.kind === k).length}</span></button>)}
      </div>
      {list.length === 0 ? (
        <div className="card"><p className="muted">{alerts.length === 0
          ? "Nothing yet. While EarningsPulse is open it checks the SEC every 30 minutes for the companies you follow; results usually come 4–6 weeks after a quarter ends."
          : "No alerts of this kind."}</p></div>
      ) : (
        <div className="inbox">
          <div className="card flush inbox-list" role="listbox" aria-label="Alerts">
            {list.map((x) => (
              <button key={x.id} role="option" aria-selected={x.id === a?.id} className={`inbox-row${x.id === a?.id ? " on" : ""}${x.read ? "" : " unread"}`} onClick={() => setSel(x.id)}>
                <span className="u-dot" />
                <CompanyLogo ticker={x.ticker} size={30} />
                <span className="grow"><span className="row between-x"><b>{alertTitle(x)}</b><span className="muted small">{shortDate(x.filed || new Date(x.created_at * 1000).toISOString())}</span></span>
                  <span className="muted small">{x.ticker} · {ALERT_KIND_LABEL[x.kind]}</span></span>
              </button>
            ))}
          </div>
          {a && (
            <div className="card inbox-detail">
              <div className="row"><CompanyLogo ticker={a.ticker} size={46} />
                <div className="col"><span className="muted small">{a.ticker} · {ALERT_KIND_LABEL[a.kind]} · {a.filed ? shortDate(a.filed) : ""}</span>
                  <h2>{alertTitle(a)}</h2></div></div>
              <p className="lede">{alertText(a)}</p>
              <div className="row wrap">
                {a.kind === "results" && a.press_tone && <span className={`pill ${a.press_tone.direction === "up" ? "up" : a.press_tone.direction === "down" ? "down" : "accent"}`}>
                  Tone {sgn(a.press_tone.tone)}{a.press_tone.direction === "up" ? " ▲" : a.press_tone.direction === "down" ? " ▼" : ""}</span>}
                {a.kind === "flag" && a.health != null && <span className="pill">Health {Math.round(a.health)}{a.health_change != null ? ` (${a.health_change >= 0 ? "+" : "−"}${Math.abs(Math.round(a.health_change))})` : ""}</span>}
                {a.important && <span className="pill warn">Important</span>}
                {a.items && a.items.length > 1 && a.items.map((i) => <span key={i.code} className="pill">{i.label}</span>)}
              </div>
              {a.kind === "results" && <p className="muted small">The full analysis follows when the quarterly or annual report is filed, usually within days.</p>}
              <div className="row wrap">
                {a.kind === "report" && (a.job_status === "running" ? <span className="muted"><span className="spinner" /> Analysing…</span>
                  : <button className="btn primary" onClick={() => open(a, a.job_status === "done" ? a.job_id : null)}>{a.job_status === "done" ? "Open the analysis" : "Analyse"}</button>)}
                {a.kind === "flag" && <button className="btn primary" onClick={() => open(a, null, "Health")}>See the red flags</button>}
                {(a.kind === "news" || a.kind === "results") && <button className="btn primary" onClick={() => open(a, null, "News")}>Open company news</button>}
                {a.kind === "results" && a.press_tone?.url && <button className="btn" onClick={() => openExternal(a.press_tone!.url)}>Press release <Icon name="external" size={13} /></button>}
                {a.url && <button className="btn ghost" onClick={() => openExternal(a.index_url || a.url)}>Filing on SEC <Icon name="external" size={13} /></button>}
              </div>
            </div>
          )}
        </div>
      )}
      {!isWeb && <div className="card row between-x wrap">
        <span className="col"><b>Mac notifications for</b><span className="muted small">Alerts always appear here; these choose which also pop up as notifications.</span></span>
        <div className="segmented compact" role="group" aria-label="Notify me about">
          {(["results", "report", "flag", "news"] as AlertKind[]).map((k) => (
            <button key={k} className={kinds.includes(k) ? "on" : ""} aria-pressed={kinds.includes(k)} onClick={() => toggleKind(k)}>
              {kinds.includes(k) && <Icon name="check" size={13} />} {ALERT_KIND_LABEL[k]}</button>))}
        </div>
      </div>}
    </div>
  );
}

// ---------------------------------------------------------------- News tab (inside a company)
export function NewsTab({ ticker }: { ticker: string }) {
  const [d, setD] = useState<NewsResponse | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setD(null); setErr("");
    api<NewsResponse>(`/api/news/${encodeURIComponent(ticker)}`).then(setD).catch((e) => setErr(String(e.message || e)));
  }, [ticker]);
  if (err) return <div className="card"><p className="error">{err}</p></div>;
  if (!d) return <div className="card"><p className="muted"><span className="spinner" /> Reading the company's announcements from the SEC…</p></div>;
  const rt = d.results_tone;
  const trend = rt.length >= 2 ? rt[rt.length - 1].tone - rt[0].tone : null;
  const min = Math.min(...rt.map((x) => x.tone), 0), max = Math.max(...rt.map((x) => x.tone), 0.01);
  const pts = rt.map((x, i) => [10 + (i * 270) / Math.max(1, rt.length - 1), 52 - ((x.tone - min) / (max - min || 1)) * 40]);
  return (
    <div className="news-grid">
      <div className="card">
        <div className="card-head"><h3>Company announcements</h3><span className="muted small">From 8-K filings · tone by {d.method}</span></div>
        {d.items.length === 0 ? <p className="muted">No 8-K announcements in the last year.</p> : (
          <ol className="timeline">
            {d.items.map((n) => (
              <li key={n.accession} className={n.results ? "results" : n.important ? "important" : ""}>
                <span className="t-date"><b>{shortDate(n.date)}</b><span className="muted small">{n.date.slice(0, 4)}</span></span>
                <span className="t-dot" />
                <div className="t-body">
                  <div className="row wrap"><b>{n.title}</b>{n.main_item && <span className="pill">Item {n.main_item}</span>}
                    {n.important && <span className="pill warn">Important</span>}
                    {n.tone != null && <span className={`pill ${n.tone > 0.05 ? "up" : n.tone < -0.05 ? "down" : ""}`}>Tone {sgn(n.tone)}</span>}</div>
                  {n.headline && <p className="t-headline">{n.headline}</p>}
                  {n.items.length > 1 && <p className="muted small">Also: {n.items.filter((i) => i.code !== n.main_item).map((i) => i.label).join(" · ")}</p>}
                  <div className="row">
                    <button className="link-btn small-l" onClick={() => openExternal(n.url)}>Filing on SEC <Icon name="external" size={12} /></button>
                    {n.document_url && <button className="link-btn small-l" onClick={() => openExternal(n.document_url!)}>Press release <Icon name="external" size={12} /></button>}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
      <div className="stack">
        <div className="card">
          <span className="kicker muted-k">Last 12 months</span>
          <p className="verdict-line small-v">{d.items.length} announcement{d.items.length === 1 ? "" : "s"}{trend != null ? (trend > 0.05 ? `. Results releases have grown more upbeat over the last ${rt.length}.` : trend < -0.05 ? `. Results releases have grown less upbeat over the last ${rt.length}.` : `. Results releases have kept a similar tone over the last ${rt.length}.`) : "."}</p>
          {rt.length >= 2 && (
            <>
              <svg width="100%" height="60" viewBox="0 0 290 60" aria-label="Press release tone over recent results">
                <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" stroke="var(--accent)" strokeWidth="2.5" />
                {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={i === pts.length - 1 ? 5 : 4} fill={i === pts.length - 1 ? "var(--amber)" : "var(--accent)"} />)}
              </svg>
              <p className="muted small">Press-release tone, last {rt.length} results: {rt.map((x) => sgn(x.tone)).join(" → ")}</p>
            </>
          )}
        </div>
        {d.expected && (
          <div className="card">
            <span className="kicker muted-k">Next results</span>
            {d.expected.confidence === "confirmed" ? <>
              <p className="verdict-line small-v">{shortDate(d.expected.date, true)} ({when(d.expected.date)}){whenOfDay(d.expected.time) ? `, ${whenOfDay(d.expected.time)}` : ""}</p>
              <p className="muted small"><span className="pill up">confirmed</span> Scheduled date from {d.expected.source ?? "your earnings calendar"}.</p>
            </> : <>
              <p className="verdict-line small-v">Expected around {shortDate(d.expected.date, true)} ({when(d.expected.date)})</p>
              <p className="muted small">Estimated from its {d.expected.basis} on {shortDate(d.expected.from!)} {d.expected.from!.slice(0, 4)}, a year earlier.</p>
            </>}
          </div>
        )}
        <div className="card">
          <p className="muted small">Companies must file an 8-K within four business days of major events: results, leadership changes, deals, new debt, restatements and more. Each one lists the "items" it covers; titles here are plain-English versions of those items.</p>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Welcome (first run)
const POPULAR: Company[] = [
  { ticker: "NVDA", name: "NVIDIA", cik: "" }, { ticker: "AAPL", name: "Apple", cik: "" }, { ticker: "MSFT", name: "Microsoft", cik: "" },
  { ticker: "AMZN", name: "Amazon", cik: "" }, { ticker: "GOOGL", name: "Alphabet", cik: "" }, { ticker: "META", name: "Meta", cik: "" },
  { ticker: "KO", name: "Coca-Cola", cik: "" }, { ticker: "JPM", name: "JPMorgan", cik: "" }, { ticker: "COST", name: "Costco", cik: "" },
  { ticker: "TSLA", name: "Tesla", cik: "" },
];

export function Welcome({ settings, onDone }: { settings: Settings | null; onDone: (followed: string[]) => void }) {
  const needId = !settings?.sec_user_agent_valid;
  const [name, setName] = useState(settings?.sec_name ?? "");
  const [email, setEmail] = useState(settings?.sec_email ?? "");
  const [picked, setPicked] = useState<Company[]>([]);
  const [q, setQ] = useState("");
  const [matches, setMatches] = useState<Company[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [idOk, setIdOk] = useState(!needId);
  useEffect(() => {
    if (!idOk || q.trim().length < 1) { setMatches([]); return; }
    const t = window.setTimeout(() => api<Company[]>(`/api/companies?q=${encodeURIComponent(q)}&limit=6`).then(setMatches).catch(() => setMatches([])), 150);
    return () => window.clearTimeout(t);
  }, [q, idOk]);
  const has = (t: string) => picked.some((p) => p.ticker === t);
  const toggle = (c: Company) => setPicked((p) => (p.some((x) => x.ticker === c.ticker) ? p.filter((x) => x.ticker !== c.ticker) : [...p, c]));
  const saveId = async () => {
    setErr("");
    try {
      await api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ sec_name: name, sec_email: email }) });
      setIdOk(true);
    } catch (e: any) { setErr(String(e.message || e)); }
  };
  const finish = async (skip = false) => {
    setBusy(true); setErr("");
    try {
      let added: string[] = [];
      if (!skip && picked.length) {
        const r = await api<{ added: string[] }>("/api/watchlist/bulk", { method: "POST", body: JSON.stringify({ tickers: picked.map((p) => p.ticker) }) });
        added = r.added;
        if (added.length) await api("/api/portfolio/analyse", { method: "POST", body: JSON.stringify({ tickers: added }) });
      }
      await api("/api/settings", { method: "PUT", body: JSON.stringify({ welcome_done: true, tour_done: true }) });
      onDone(added);
    } catch (e: any) { setErr(String(e.message || e)); setBusy(false); }
  };
  return (
    <div className="welcome" role="dialog" aria-label="Welcome to EarningsPulse">
      <div className="welcome-hero" data-tauri-drag-region>
        <div className="row" data-tauri-drag-region><img src="/icon.svg" width={34} height={34} alt="" className="app-mark" /><b>EarningsPulse</b></div>
        <Pulse height={90} />
        <h1 className="display">Every quarter,<br />in plain words.</h1>
        <p>EarningsPulse reads what US companies file with the SEC and tells you whether things are getting better or worse, and why.</p>
        <div className="readings">
          {[["Tone", "How confident management sounds, sentence by sentence."],
            ["Health", "A 0 to 100 score from growth, margins, cash and debt."],
            ["Red flags", "Warning signs accountants look for: manipulation, distress, and profit that cash doesn't back up."]].map(([t, d], i) => (
            <div key={t}><span className="kicker">Reading {i + 1}</span><b>{t}</b><span>{d}</span></div>))}
        </div>
      </div>
      <div className="welcome-side">
        <div className="drag-region" data-tauri-drag-region />
        {!idOk ? (
          <>
            <span className="kicker">Step 1 of 2</span>
            <h2 className="display small-d">First, tell the SEC who you are.</h2>
            <p className="muted">The SEC asks every app that downloads filings for a name and e-mail. It's sent only to sec.gov, never anywhere else.</p>
            <div className="wl-form">
              <label>Name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Jane Doe" autoFocus /></label>
              <label>E-mail<input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="jane@example.com" type="email" onKeyDown={(e) => { if (e.key === "Enter") saveId(); }} /></label>
            </div>
            {err && <p className="error small">{err}</p>}
            <div className="grow" />
            <div className="row between-x"><span className="muted small">For learning and research. Not investment advice.</span>
              <button className="btn primary" onClick={saveId} disabled={!name.trim() || !email.trim()}>Continue</button></div>
          </>
        ) : (
          <>
            <span className="kicker">{needId ? "Step 2 of 2" : "Get started"}</span>
            <h2 className="display small-d">Pick a few companies to follow.</h2>
            <p className="muted">You'll get a summary on the Today screen and an alert when they report. You can change this any time in Portfolio.</p>
            <div className="search-box">
              <Icon name="search" size={16} />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search any US-listed company" aria-label="Search companies" />
            </div>
            {matches.length > 0 && (
              <div className="match-list">
                {matches.map((m) => <button key={m.ticker} className={`wl-pick${has(m.ticker) ? " on" : ""}`} onClick={() => { toggle(m); setQ(""); }}>
                  <CompanyLogo ticker={m.ticker} size={26} /><b>{m.ticker}</b><span className="muted small">{shortName(m.name)}</span></button>)}
              </div>
            )}
            <span className="muted small">Popular</span>
            <div className="wl-picks">
              {[...POPULAR, ...picked.filter((p) => !POPULAR.some((x) => x.ticker === p.ticker))].map((c) => (
                <button key={c.ticker} className={`wl-pick${has(c.ticker) ? " on" : ""}`} onClick={() => toggle(c)} aria-pressed={has(c.ticker)}>
                  <CompanyLogo ticker={c.ticker} size={26} /><b>{c.ticker}</b>{has(c.ticker) && <Icon name="check" size={13} />}</button>))}
            </div>
            {err && <p className="error small">{err}</p>}
            <div className="grow" />
            <div className="row between-x">
              <button className="link-btn" onClick={() => finish(true)} disabled={busy}>Skip for now</button>
              <button className="btn primary" onClick={() => finish()} disabled={busy || !picked.length}>
                {busy ? <><span className="spinner" /> Setting up…</> : picked.length ? `Follow ${picked.length} compan${picked.length === 1 ? "y" : "ies"}` : "Pick at least one"}</button>
            </div>
            <p className="muted small">Each company is analysed once in the background ({FIRST_RUN} each the first time).</p>
          </>
        )}
      </div>
    </div>
  );
}
