import { isWeb } from "./webstore";
import { MacDownload } from "./MacDownload";
import { useCallback, useEffect, useRef, useState } from "react";
import { alertText, alertTitle, api, applyTextScale, notify, openExternal, TEXT_SCALES, waitForEngine, type Alert, type Company, type Guide, type Settings, type UpdateInfo, type WatchResponse, type WhatsNewResponse } from "./api";
import { WhatsNewSheet } from "./WhatsNew";
import { AlertsPage, DiscoverPage, TodayPage, Welcome } from "./Front";
import Analyze, { type OpenRequest } from "./Analyze";
import PortfolioPage from "./Portfolio";
import ComparePage from "./Compare";
import Models from "./Models";
import { GuidePage, SettingsPage } from "./Pages";
import { AppMark, Icon } from "./components";
import { CommandPalette, MOD, Tour, TOUR, UpdateBanner, type Command } from "./Extras";

type Page = "today" | "discover" | "analyze" | "portfolio" | "alerts" | "compare" | "models" | "guide" | "settings";

const NAV: { id: Page; label: string; icon: string }[] = [
  { id: "today", label: "Today", icon: "pulse" },
  { id: "discover", label: "Discover", icon: "compass" },
  { id: "analyze", label: "Analyze", icon: "analyze" },
  { id: "portfolio", label: "Portfolio", icon: "star" },
  { id: "alerts", label: "Alerts", icon: "bell" },
  { id: "models", label: "Models", icon: "models" },
  { id: "guide", label: "Guide", icon: "guide" },
  { id: "settings", label: "Settings", icon: "settings" },
];
const MAIN_NAV: Page[] = ["today", "discover", "analyze", "portfolio", "alerts"];
const BOTTOM_NAV: Page[] = isWeb ? ["guide", "settings"] : ["models", "guide", "settings"];

function systemTheme(): "light" | "dark" {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export default function App() {
  const [ready, setReady] = useState(false);
  const [bootError, setBootError] = useState("");
  const [bootSecs, setBootSecs] = useState(0);
  const [page, setPage] = useState<Page>("today");
  const [welcome, setWelcome] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  // phones scroll the whole page (not an inner pane), so start each screen at the top
  useEffect(() => { if (window.matchMedia?.("(max-width: 760px)").matches) window.scrollTo(0, 0); }, [page]);
  const [wn, setWn] = useState<WhatsNewResponse | null>(null);
  const [wnOpen, setWnOpen] = useState<WhatsNewResponse["show"] | null>(null);
  const [settingsSection, setSettingsSection] = useState<{ id: string; at: number } | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [guide, setGuide] = useState<Guide | null>(null);
  const [guideTarget, setGuideTarget] = useState<string | null>(null);
  const openGuide = useCallback((key: string) => { setGuideTarget(key); setPage("guide"); }, []);
  const clearGuideTarget = useCallback(() => setGuideTarget(null), []);
  const [watch, setWatch] = useState<WatchResponse | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [openReq, setOpenReq] = useState<OpenRequest | null>(null);
  const notified = useRef<Set<string>>(new Set());
  const startedAt = useRef(Date.now() / 1000);
  const [themePref, setThemePref] = useState<Settings["theme"]>("system");
  const [sysTheme, setSysTheme] = useState(systemTheme());
  const theme = themePref === "system" ? sysTheme : themePref;
  const [textScale, setTextScaleState] = useState(1);
  const [glass, setGlassState] = useState<Settings["glass"]>("frosted");
  useEffect(() => { document.documentElement.dataset.glass = glass; }, [glass]);
  const [tourStep, setTourStep] = useState<number | null>(null);
  const [palette, setPalette] = useState(false);
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [hiddenUpdate, setHiddenUpdate] = useState(() => { try { return localStorage.getItem("ep.hideUpdate") || ""; } catch { return ""; } });

  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    const fn = () => setSysTheme(systemTheme());
    mq?.addEventListener("change", fn);
    return () => mq?.removeEventListener("change", fn);
  }, []);
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);

  const loadSettings = useCallback(async () => {
    const s = await api<Settings>("/api/settings");
    setSettings(s);
    setThemePref(s.theme);
    setTextScaleState(s.text_scale || 1);
    setGlassState(s.glass || "frosted");
    applyTextScale(s.text_scale || 1);
    return s;
  }, []);

  useEffect(() => {
    waitForEngine((s) => setBootSecs(s))
      .then(async () => {
        const s = await loadSettings();
        setGuide(await api<Guide>("/api/guide"));
        const w = await api<WatchResponse>("/api/watchlist").catch(() => null);
        const notes = await api<WhatsNewResponse>("/api/whatsnew").catch(() => null);
        setWn(notes);
        const followed = (w?.items.length ?? 0) > 0;
        setReady(true);
        if (!s.welcome_done && !followed) {                            // brand-new: the Welcome screen, no "what's new"
          setWelcome(true);
          if (notes) api("/api/settings", { method: "PUT", body: JSON.stringify({ whatsnew_seen: notes.current }) }).catch(() => {});
        }
        else if (notes && notes.show.length) setWnOpen(notes.show);    // updated since last time: show the highlights once
        else if (!s.sec_user_agent_valid) setPage("settings");
        else if (!s.tour_done) setTourStep(0);
      })
      .catch((e) => setBootError(String(e.message || e)));
  }, [loadSettings]);

  // watchlist + alerts: the engine checks SEC; we poll it and turn new alerts into notifications
  const loadWatch = useCallback(async () => {
    const [w, a] = await Promise.all([api<WatchResponse>("/api/watchlist"), api<Alert[]>("/api/alerts")]);
    setWatch(w); setAlerts(a);
    const kinds = settingsRef.current?.alert_kinds ?? ["results", "report", "flag", "news"];
    for (const x of a) {
      if (x.read || notified.current.has(x.id)) continue;
      notified.current.add(x.id);
      if (x.created_at >= startedAt.current - 5 && kinds.includes(x.kind)) notify(`${x.ticker}: ${alertTitle(x).toLowerCase()}`,
        alertText(x) + (x.kind === "report" ? " Analysing it now; it'll be ready in Alerts." : ""));
    }
  }, []);
  const settingsRef = useRef<Settings | null>(null);
  useEffect(() => { settingsRef.current = settings; }, [settings]);
  const busy = (watch?.batch.queued ?? 0) + (watch?.batch.running ?? 0) > 0;
  useEffect(() => {
    if (!ready) return;
    loadWatch().catch(() => {});
    // every 20 s, or every 5 s while companies are being analysed in the background (so Today fills in)
    const t = window.setInterval(() => loadWatch().catch(() => {}), busy ? 5000 : 20000);
    return () => window.clearInterval(t);
  }, [ready, loadWatch, busy]);
  const watched = new Set((watch?.items ?? []).map((i) => i.ticker));
  const toggleWatch = async (ticker: string) => {
    if (watched.has(ticker)) await api(`/api/watchlist/${encodeURIComponent(ticker)}`, { method: "DELETE" });
    else await api("/api/watchlist", { method: "POST", body: JSON.stringify({ ticker }) });
    await loadWatch();
  };
  const openCompany = (c: { ticker: string; name: string }, jobId?: string | null, tab?: string) => {
    setOpenReq({ company: { ticker: c.ticker, name: c.name, cik: "" }, jobId: jobId ?? undefined, tab, at: Date.now() });
    setPage("analyze");
  };
  const [compareSet, setCompareSet] = useState<string[]>([]);
  const [compareFrom, setCompareFrom] = useState<Page>("portfolio");
  const startCompare = (tickers: string[]) => { setCompareFrom(page); setCompareSet(tickers); setPage("compare"); };
  const unread = alerts.filter((a) => !a.read).length;

  // update check: shortly after launch, then every 6 hours (the engine caches GitHub's answer)
  const checkUpdate = useCallback(async (force = false) => {
    const u = await api<UpdateInfo>(`/api/update${force ? "?force=true" : ""}`);
    setUpdate(u);
    return u;
  }, []);
  useEffect(() => {
    if (!ready) return;
    const first = window.setTimeout(() => checkUpdate().catch(() => {}), 4000);
    const t = window.setInterval(() => checkUpdate().catch(() => {}), 6 * 3600 * 1000);
    return () => { window.clearTimeout(first); window.clearInterval(t); };
  }, [ready, checkUpdate]);
  const hideUpdate = () => {
    if (!update?.latest) return;
    setHiddenUpdate(update.latest);
    try { localStorage.setItem("ep.hideUpdate", update.latest); } catch { /* fine */ }
  };

  const setTextScale = async (v: number) => {
    const scale = Math.min(1.5, Math.max(1, v));
    setTextScaleState(scale);
    applyTextScale(scale);
    try { await api("/api/settings", { method: "PUT", body: JSON.stringify({ text_scale: scale }) }); } catch { /* keep local choice */ }
  };
  const setGlass = async (g: Settings["glass"]) => {
    setGlassState(g);
    try { setSettings(await api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ glass: g }) })); } catch { /* keep local choice */ }
  };
  const closeTour = async () => {
    setTourStep(null);
    if (!settings?.sec_user_agent_valid) setPage("settings");
    try { setSettings(await api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ tour_done: true }) })); } catch { /* shown again next time */ }
  };
  const go = (p: Page) => { setPage(p); setPalette(false); };
  /** Feedback goes to the studio's contact form, with this app and version filled in (nothing else is sent). */
  const sendFeedback = () => {
    const v = wn?.current ? `&v=${encodeURIComponent(wn.current)}` : "";
    openExternal(`https://zabriskielabs.com/contact?topic=feedback&app=earningspulse-${isWeb ? "web" : "mac"}${v}`).catch(() => {});
  };
  const closeWhatsNew = useCallback(() => {
    setWnOpen(null);
    if (wn) api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ whatsnew_seen: wn.current }) }).then(setSettings).catch(() => {});
  }, [wn]);
  const openWhatsNew = () => {
    if (!wn) return;
    const cur = wn.current.split(".").slice(0, 2).join(".");
    setWnOpen(wn.show.length ? wn.show : wn.all.filter((n) => n.version.startsWith(cur + ".")));
  };
  /** "Show me" from What's new: a screen, a company tab, a Settings section, the tour or ⌘K. */
  const showMe = (t: string) => {
    const [what, arg] = t.split(":");
    if (what === "tour") { setTourStep(0); return; }
    if (what === "palette") { setPalette(true); return; }
    if (what === "settings") { setSettingsSection({ id: arg || "identity", at: Date.now() }); setPage("settings"); return; }
    if (what === "analyze") {
      const first = watch?.items?.[0];
      if (first) openCompany(first, null, arg); else setPage("analyze");
      return;
    }
    if (NAV.some((n) => n.id === what)) setPage(what as Page);
  };

  // keyboard: ⌘K palette, ⌘1-5 screens, ⌘, settings, ⌘+/⌘-/⌘0 text size
  useEffect(() => {
    if (!ready) return;
    const fn = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === "k") { e.preventDefault(); setPalette((p) => !p); return; }
      if (tourStep !== null) return;
      if (k >= "1" && k <= "5" && !e.shiftKey) { e.preventDefault(); go(MAIN_NAV[Number(k) - 1]); }
      else if (k === ",") { e.preventDefault(); go("settings"); }
      else if (k === "=" || k === "+") { e.preventDefault(); setTextScale(TEXT_SCALES.find((x) => x > textScale + 0.01) ?? 1.5); }
      else if (k === "-") { e.preventDefault(); setTextScale([...TEXT_SCALES].reverse().find((x) => x < textScale - 0.01) ?? 1); }
      else if (k === "0") { e.preventDefault(); setTextScale(1); }
    };
    window.addEventListener("keydown", fn);
    return () => window.removeEventListener("keydown", fn);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, tourStep, textScale]);

  const commands: Command[] = [
    ...NAV.filter((n) => !isWeb || n.id !== "models").map((n) => ({ id: "go:" + n.id, label: `Go to ${n.label}`, hint: MAIN_NAV.includes(n.id) ? `${MOD}${MAIN_NAV.indexOf(n.id) + 1}` : n.id === "settings" ? `${MOD},` : undefined, icon: n.icon, run: () => go(n.id) })),
    { id: "theme", label: theme === "dark" ? "Switch to light mode" : "Switch to dark mode", hint: "Theme: dark / light", icon: theme === "dark" ? "sun" : "moon",
      run: () => changeTheme(theme === "dark" ? "light" : "dark") },
    { id: "check", label: "Check for new filings now", hint: "Portfolio", icon: "refresh",
      run: () => { api("/api/watchlist/check", { method: "POST" }).then(() => loadWatch()).catch(() => {}); go("alerts"); } },
    { id: "bigger", label: "Make text larger", hint: `${MOD}+`, icon: "plus", run: () => setTextScale(TEXT_SCALES.find((x) => x > textScale + 0.01) ?? 1.5) },
    { id: "normal", label: "Normal text size", hint: `${MOD}0`, icon: "search", run: () => setTextScale(1) },
    { id: "backup", label: "Back up or restore your portfolio", hint: "Settings", icon: "download", run: () => go("settings") },
    { id: "update", label: "Check for app updates", hint: "Settings", icon: "refresh", run: () => { checkUpdate(true).catch(() => {}); go("settings"); } },
    { id: "tour", label: "Take the tour again", icon: "spark", run: () => setTourStep(0) },
    { id: "whatsnew", label: "What's new in this version", hint: "Release highlights", icon: "spark", run: () => { setPalette(false); openWhatsNew(); } },
    { id: "feedback", label: "Send feedback", hint: "Opens a short form", icon: "mail", run: () => { setPalette(false); sendFeedback(); } },
  ];
  const paletteOpen = (c: Company) => openCompany(c);
  const tourNav = tourStep !== null ? TOUR[tourStep].nav : undefined;
  const navButton = (n: (typeof NAV)[number]) => {
    const i = MAIN_NAV.indexOf(n.id);
    return (
      <button key={n.id} className={`nav${page === n.id || (page === "compare" && n.id === "portfolio") ? " on" : ""}${tourNav === n.id ? " tour-hl" : ""}`}
        onClick={() => setPage(n.id)} aria-current={page === n.id ? "page" : undefined} title={i >= 0 ? `${n.label} (${MOD}${i + 1})` : n.label}>
        <Icon name={n.icon} /> {n.label}
        {n.id === "alerts" && unread > 0 && <span className="count" aria-label={`${unread} new alerts`}>{unread}</span>}
        {n.id === "settings" && settings && !settings.sec_user_agent_valid && <span className="dot-alert" />}
      </button>
    );
  };

  const changeTheme = async (t: Settings["theme"]) => {
    setThemePref(t);
    try { await api("/api/settings", { method: "PUT", body: JSON.stringify({ theme: t }) }); } catch { /* keep local choice */ }
  };

  if (!ready) {
    return (
      <div className="boot">
        <AppMark size={84} />
        <h1>EarningsPulse</h1>
        {bootError ? <p className="error">{bootError} Please quit and reopen the app. If it keeps happening, check the engine log in
          ~/Library/Application Support/EarningsPulse/logs.</p>
          : <p className="muted">{bootSecs < 3 ? "Starting…" : "Starting the analysis engine (the first launch takes a little longer)…"}</p>}
        {!bootError && <div className="bar slim"><div className="indeterminate" /></div>}
      </div>
    );
  }

  return (
    <div className="shell">
      {/* The whole sidebar background (not its buttons) and the strip above each page move the window */}
      <aside className="sidebar" data-tauri-drag-region>
        <div className="drag-region" data-tauri-drag-region />
        <div className="brand" data-tauri-drag-region><AppMark size={34} /><div data-tauri-drag-region><b data-tauri-drag-region>EarningsPulse</b><span data-tauri-drag-region>Sentiment &amp; health from every quarterly result</span></div></div>
        <button className="search-field" onClick={() => setPalette(true)} aria-label={`Search companies and commands (${MOD}K)`}>
          <Icon name="search" size={16} /> <span>Search</span> <kbd>{MOD}K</kbd>
        </button>
        <nav aria-label="Screens" className="nav-main">
          {NAV.filter((n) => MAIN_NAV.includes(n.id)).map((n) => navButton(n))}
        </nav>
        {(watch?.items?.length ?? 0) > 0 && (
          <div className="watching" aria-label="Companies you follow">
            <span className="side-label" data-tauri-drag-region>Watching</span>
            {watch!.items.slice(0, 8).map((w) => {
              const r = w.verdict?.startsWith("Improving") ? "up" : w.verdict?.startsWith("Deteriorating") ? "down" : w.verdict ? "flat" : "";
              const fresh = alerts.some((a) => !a.read && a.ticker === w.ticker);
              return (
                <button key={w.ticker} className="watch-item" onClick={() => openCompany({ ticker: w.ticker, name: w.name })}
                  title={`${w.name}${w.verdict ? ` · ${w.verdict}` : ""}${w.red_flags ? ` · ${w.red_flags} red flag${w.red_flags > 1 ? "s" : ""}` : ""}`}>
                  <b>{w.ticker}</b>
                  {fresh && <span className="dot-new" aria-label="new filing" />}
                  {(w.red_flags ?? 0) > 0 && <Icon name="flag" size={12} />}
                  <span className={`trend ${r}`} aria-label={w.verdict ?? "not analysed"}>{r === "up" ? "▲" : r === "down" ? "▼" : r === "flat" ? "●" : ""}</span>
                </button>
              );
            })}
            {watch!.items.length > 8 && <button className="watch-more" onClick={() => setPage("portfolio")}>+{watch!.items.length - 8} more in Portfolio</button>}
          </div>
        )}
        <div className="sidebar-fill" data-tauri-drag-region />
        <nav aria-label="More" className="nav-bottom">{NAV.filter((n) => BOTTOM_NAV.includes(n.id)).map((n) => navButton(n))}</nav>
        <div className="sidebar-foot">
          <button className="theme-toggle feedback" onClick={sendFeedback} title="Tell us what works and what doesn't">
            <Icon name="mail" /> Send feedback
          </button>
          <button className="theme-toggle" onClick={() => changeTheme(theme === "dark" ? "light" : "dark")} title="Switch light / dark">
            <Icon name={theme === "dark" ? "sun" : "moon"} /> {theme === "dark" ? "Light mode" : "Dark mode"}
          </button>
          <p>{isWeb ? "Not investment advice. Your lists stay in this browser." : "Not investment advice. Runs locally on your Mac."}</p>
        </div>
      </aside>
      {/* phones: a top bar (search, more) instead of the sidebar's top half; the main screens become a tab bar */}
      <header className="mobile-bar">
        <button className="mb-brand" onClick={() => setPage("today")} aria-label="EarningsPulse, go to Today"><AppMark size={28} /><b>EarningsPulse</b></button>
        <button className="mb-icon" onClick={() => setPalette(true)} aria-label="Search companies and commands"><Icon name="search" /></button>
        <button className="mb-icon" onClick={() => setMoreOpen((o) => !o)} aria-label="More: guide, settings and appearance" aria-expanded={moreOpen}><Icon name="settings" />
          {settings && !settings.sec_user_agent_valid && <span className="dot-alert" />}</button>
      </header>
      {moreOpen && (
        <div className="mb-sheet" role="dialog" aria-label="More" onClick={() => setMoreOpen(false)}>
          <div className="mb-sheet-in" onClick={(e) => e.stopPropagation()}>
            {NAV.filter((n) => BOTTOM_NAV.includes(n.id)).map((n) => (
              <button key={n.id} className="mb-row" onClick={() => { setPage(n.id); setMoreOpen(false); }}><Icon name={n.icon} /> {n.label}</button>
            ))}
            <button className="mb-row" onClick={() => { sendFeedback(); setMoreOpen(false); }}><Icon name="mail" /> Send feedback</button>
            <button className="mb-row" onClick={() => { changeTheme(theme === "dark" ? "light" : "dark"); setMoreOpen(false); }}>
              <Icon name={theme === "dark" ? "sun" : "moon"} /> {theme === "dark" ? "Light mode" : "Dark mode"}</button>
            <p className="muted small">{isWeb ? "Not investment advice. Your lists stay in this browser." : "Not investment advice. Runs locally on your Mac."}</p>
          </div>
        </div>
      )}
      <main className={isWeb ? "main web" : "main"} aria-label={NAV.find((n) => n.id === page)?.label ?? "Compare"}>
        <div className="drag-region top" data-tauri-drag-region />
        {isWeb && <MacDownload />}
        {update?.newer && update.latest !== hiddenUpdate && <UpdateBanner info={update} onDismiss={hideUpdate} />}
        {page === "today" && <TodayPage open={openCompany} goDiscover={() => setPage("discover")} goPortfolio={() => setPage("portfolio")}
          goAlerts={() => setPage("alerts")} goSettings={() => setPage("settings")} secOk={!!settings?.sec_user_agent_valid}
          version={alerts.length * 1000 + (watch?.batch.done ?? 0) + (watch?.items.length ?? 0) * 7} />}
        {page === "discover" && <DiscoverPage open={openCompany} watched={watched} toggleWatch={toggleWatch} secOk={!!settings?.sec_user_agent_valid} goSettings={() => setPage("settings")} />}
        {page === "alerts" && <AlertsPage alerts={alerts} reload={loadWatch} open={openCompany} settings={settings} onSettings={setSettings} />}
        {page === "analyze" && <Analyze theme={theme} guide={guide} secOk={!!settings?.sec_user_agent_valid} goAI={() => showMe("settings:ai")}
          goSettings={() => setPage("settings")} goModels={() => setPage("models")} openGuide={openGuide}
          openReq={openReq} watched={watched} toggleWatch={toggleWatch} portfolio={watch?.items ?? []} startCompare={startCompare} />}
        {page === "compare" && <ComparePage tickers={compareSet} theme={theme} guide={guide} openGuide={openGuide}
          back={() => setPage(compareFrom)} openCompany={openCompany} />}
        {page === "portfolio" && <PortfolioPage watch={watch} alerts={alerts} secOk={!!settings?.sec_user_agent_valid} reload={loadWatch}
          open={openCompany} goSettings={() => setPage("settings")} startCompare={startCompare} goAlerts={() => setPage("alerts")} />}
        {page === "models" && <Models />}
        {page === "guide" && <GuidePage guide={guide} target={guideTarget} clearTarget={clearGuideTarget} />}
        {page === "settings" && <SettingsPage settings={settings} onSaved={(s) => setSettings(s)} theme={themePref} setTheme={changeTheme}
          goModels={() => setPage("models")} textScale={textScale} setTextScale={setTextScale} startTour={() => setTourStep(0)}
          update={update} checkUpdate={checkUpdate} reloadWatch={loadWatch} glass={glass} setGlass={setGlass}
          section={settingsSection} history={wn?.all ?? []} openWhatsNew={openWhatsNew} showMe={showMe} />}
      </main>
      {tourStep !== null && <Tour step={tourStep} setStep={(n) => { setTourStep(n); const nav = TOUR[n].nav; if (nav) setPage(nav as Page); }} onClose={closeTour} />}
      {wnOpen && wn && <WhatsNewSheet notes={wnOpen} current={wn.current} onOpen={showMe} onClose={closeWhatsNew} />}
      {welcome && <Welcome settings={settings} onDone={async () => { setWelcome(false); await loadSettings(); await loadWatch().catch(() => {}); setPage("today"); }} />}
      {palette && <CommandPalette commands={commands} secOk={!!settings?.sec_user_agent_valid} openCompany={paletteOpen} onClose={() => setPalette(false)} />}
    </div>
  );
}
