// Web version only (built with VITE_WEB=1). The web server is shared by everyone and stores nothing personal,
// so each visitor's followed companies, read alerts and display settings live here, in their own browser.
// The list of followed (and recently opened) tickers goes to the server with every request.

export const isWeb = import.meta.env.VITE_WEB === "1";
/** How long a company's first analysis takes: the web server has 2 CPUs and shares them; a Mac is faster. */
export const FIRST_RUN = isWeb ? "a few minutes" : "about a minute";

export const MAC_APP_URL = "https://github.com/zabriskieone/earnings-sentiment/releases/latest";

type Store = {
  watch: string[];               // followed tickers, newest last
  added: Record<string, string>; // when each was followed (YYYY-MM-DD): alerts are filings after that, as on the Mac
  recent: string[];              // recently opened tickers, newest first
  read: string[];                // alert ids (SEC accession numbers) already read
  cleared: string[];             // alert ids cleared from the inbox
  settings: Record<string, unknown>; // theme, glass, text size, tour/welcome done, what's new seen
};

const KEY = "earningspulse.web.v1";
const EMPTY: Store = { watch: [], added: {}, recent: [], read: [], cleared: [], settings: {} };
const today = () => new Date().toISOString().slice(0, 10);
let mem: Store | null = null;

function load(): Store {
  if (mem) return mem;
  try {
    const raw = localStorage.getItem(KEY);
    mem = raw ? { ...EMPTY, ...JSON.parse(raw) } : { ...EMPTY };
  } catch {
    mem = { ...EMPTY }; // private window or storage blocked: works for this visit only
  }
  // companies followed before follow dates were kept count from today (no burst of old alerts)
  const missing = mem!.watch.filter((t) => !mem!.added?.[t]);
  if (missing.length) {
    mem = { ...mem!, added: { ...(mem!.added || {}), ...Object.fromEntries(missing.map((t) => [t, today()])) } };
    save(mem);
  }
  return mem!;
}

function save(s: Store) {
  mem = s;
  try {
    localStorage.setItem(KEY, JSON.stringify(s));
  } catch {
    /* storage blocked: keep it in memory */
  }
}

export function webHeaders(): Record<string, string> {
  const s = load();
  return { "X-EP-Watch": s.watch.map((t) => (s.added[t] ? `${t}@${s.added[t]}` : t)).join(","),
           "X-EP-Recent": s.recent.join(","), "X-EP-Read": s.read.slice(-200).join(",") };
}

export function rememberOpened(ticker: string) {
  const s = load();
  const t = ticker.toUpperCase();
  save({ ...s, recent: [t, ...s.recent.filter((x) => x !== t)].slice(0, 20) });
}

const SETTINGS_KEYS = ["theme", "glass", "text_scale", "tour_done", "welcome_done", "whatsnew_seen", "alert_kinds"];
const keep = (n: number) => (xs: string[]) => xs.slice(-n);

type Forward = <T>(path: string, init?: RequestInit) => Promise<T>;

// Analyses this browser started in the background (Welcome, adding companies). The web has no shared queue,
// so the app learns when they finish from here, the same way the Mac app learns it from its queue.
const started = new Map<string, { job: string; status: "running" | "done" | "error" }>();

async function startAnalysis(forward: Forward, ticker: string) {
  const r = await forward<{ job_id: string }>("/api/analyses", { method: "POST", body: JSON.stringify({ ticker, quarters: 8 }) });
  started.set(ticker, { job: r.job_id, status: "running" });
}

async function batchSummary(forward: Forward) {
  await Promise.all([...started.entries()].filter(([, v]) => v.status === "running").map(async ([t, v]) => {
    try {
      const st = await forward<{ status: string }>(`/api/analyses/${v.job}?wait=false`);
      if (st.status !== "running") started.set(t, { ...v, status: st.status === "done" ? "done" : "error" });
    } catch {
      started.set(t, { ...v, status: "error" }); // e.g. the server restarted
    }
  }));
  const vals = [...started.values()];
  return { queued: 0, running: vals.filter((v) => v.status === "running").length,
           done: vals.filter((v) => v.status === "done").length, errors: vals.filter((v) => v.status === "error").length };
}
type Alert = { id: string; read: boolean };

/** Handle the personal calls in the browser. Returns undefined when the server should answer instead. */
export async function webLocal(path: string, init: RequestInit, forward: Forward): Promise<unknown> {
  const method = (init.method || "GET").toUpperCase();
  const body = init.body ? JSON.parse(String(init.body)) : {};
  const s = load();

  if (path === "/api/settings") {
    if (method === "PUT") {
      const patch = Object.fromEntries(Object.entries(body).filter(([k]) => SETTINGS_KEYS.includes(k)));
      save({ ...s, settings: { ...s.settings, ...patch } });
    }
    const server = await forward<Record<string, unknown>>("/api/settings");
    return { ...server, ...load().settings };
  }
  if (path === "/api/watchlist" && method === "POST") {
    const item = await forward<{ ticker: string }>("/api/watchlist", { method: "POST", body: JSON.stringify(body) });
    save({ ...s, watch: keep(50)([...s.watch.filter((t) => t !== item.ticker), item.ticker]),
           added: { ...s.added, [item.ticker]: s.added[item.ticker] ?? today() } });
    return item;
  }
  if (path === "/api/watchlist/bulk") {
    const added: string[] = [], failed: { ticker: string; error: string }[] = [];
    for (const raw of [...new Set((body.tickers as string[]).map((t) => t.trim().toUpperCase().replace(/^\$/, "")).filter(Boolean))]) {
      try {
        added.push((await webLocal("/api/watchlist", { method: "POST", body: JSON.stringify({ ticker: raw }) }, forward) as { ticker: string }).ticker);
      } catch (e) {
        failed.push({ ticker: raw, error: String((e as Error).message || e) });
      }
    }
    return { added, failed };
  }
  if (path.startsWith("/api/watchlist/") && method === "DELETE") {
    const t = decodeURIComponent(path.split("/").pop() || "").toUpperCase();
    const { [t]: _gone, ...added } = s.added;
    save({ ...s, watch: s.watch.filter((x) => x !== t), added });
    return { ok: true };
  }
  if (path === "/api/watchlist/check") return { new: [], busy: false };
  if (path === "/api/watchlist" && method === "GET") {
    const [wl, alerts, batch] = await Promise.all([forward<{ items: { ticker: string }[] }>("/api/watchlist"),
      webLocal("/api/alerts", {}, forward) as Promise<Alert[]>, batchSummary(forward)]);
    const items = wl.items.map((i) => ({ ...i, batch: started.has(i.ticker) ? { status: started.get(i.ticker)!.status, job_id: started.get(i.ticker)!.job } : null }));
    return { ...wl, items, batch, unread: alerts.filter((a) => !a.read).length };
  }
  if (path === "/api/alerts" && method === "GET") {
    const all = await forward<Alert[]>("/api/alerts");
    const ids = new Set(all.map((a) => a.id));
    // keep only what's still in the inbox, so the lists (and the header that carries them) stay short
    save({ ...load(), read: load().read.filter((x) => ids.has(x)), cleared: load().cleared.filter((x) => ids.has(x)) });
    const read = new Set(load().read), cleared = new Set(load().cleared);
    return all.filter((a) => !cleared.has(a.id)).map((a) => ({ ...a, read: a.read || read.has(a.id) }));
  }
  if (path === "/api/alerts/read") {
    const ids = body.id ? [body.id as string] : (await forward<Alert[]>("/api/alerts")).map((a) => a.id);
    save({ ...s, read: keep(400)([...new Set([...s.read, ...ids])]) });
    return { ok: true };
  }
  if (path === "/api/alerts" && method === "DELETE") {
    const ids = (await forward<Alert[]>("/api/alerts")).map((a) => a.id);
    save({ ...s, cleared: keep(400)([...new Set([...s.cleared, ...ids])]) });
    return { ok: true };
  }
  if (path === "/api/history" && method === "DELETE") {
    save({ ...s, recent: [] });
    return { ok: true };
  }
  if (path === "/api/analyses" && method === "POST" && body.ticker) rememberOpened(body.ticker);
  if (path === "/api/whatsnew") {
    // the "What's new" sheet is about Mac app updates; the web version updates itself quietly
    return { ...(await forward<Record<string, unknown>>("/api/whatsnew")), show: [] };
  }
  if (path === "/api/storage") return { data_dir: "", sizes: { filings: 0, models: 0, summaries: 0, logs: 0 } };
  if (path.startsWith("/api/update")) return { current: import.meta.env.VITE_APP_VERSION || "", newer: false };
  if (path === "/api/portfolio/analyse") {
    if (method === "DELETE") return { queued: 0, running: 0, done: 0, errors: 0 };
    // no shared queue on the web: start each company's analysis (the server runs two at a time)
    const tickers = ((body.tickers as string[] | undefined) ?? s.watch).slice(0, 10);
    const started: string[] = [];
    const queued: string[] = [];
    for (const t of tickers) {
      try {
        await startAnalysis(forward, t);
        queued.push(t);
      } catch {
        break; // most likely the hourly limit; the rest can be opened one by one
      }
    }
    return { ...(await batchSummary(forward)), started: queued };
  }
  return undefined;
}
