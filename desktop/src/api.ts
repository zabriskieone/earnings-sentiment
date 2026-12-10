// Talks to the local EarningsPulse engine (Python, bundled inside the app).
// In the Mac app, Tauri tells us the engine's address and per-launch token.
// For development in a normal browser, pass ?engine=http://127.0.0.1:8765&token=...

export type Engine = { url: string; token: string; data_dir?: string; default_data_dir?: string; log_file?: string };

export const isTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
import { isWeb, webHeaders, webLocal } from "./webstore";

let engine: Engine | null = null;

export async function getEngine(): Promise<Engine> {
  if (engine) return engine;
  if (isWeb) {
    engine = { url: "", token: "" }; // the web app and its engine share one address
  } else if (isTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    engine = await invoke<Engine>("engine_info");
  } else {
    const p = new URLSearchParams(window.location.search);
    // served by the engine itself (start.sh / start.bat): same address; Vite dev server (port 1420): the default engine
    const sameOrigin = window.location.protocol.startsWith("http") && window.location.port !== "1420";
    engine = {
      url: p.get("engine") || import.meta.env.VITE_ENGINE_URL || (sameOrigin ? window.location.origin : "http://127.0.0.1:8765"),
      token: p.get("token") || import.meta.env.VITE_ENGINE_TOKEN || "",
    };
  }
  return engine;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (isWeb) {
    let local: unknown;
    try {
      local = await webLocal(path, init, serverApi);
    } catch (err) {
      if (err instanceof ApiError) throw err;
      throw new ApiError(String((err as Error).message || err), 400);
    }
    if (local !== undefined) return local as T;
  }
  return serverApi<T>(path, init);
}

async function serverApi<T>(path: string, init: RequestInit = {}): Promise<T> {
  const e = await getEngine();
  const res = await fetch(e.url + path, {
    ...init,
    headers: { "X-EP-Token": e.token, "Content-Type": "application/json", ...(isWeb ? webHeaders() : {}), ...(init.headers || {}) },
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* not JSON */
    }
    throw new ApiError(msg, res.status);
  }
  return (await res.json()) as T;
}

/** Wait until the engine answers (it takes a moment to start after launch). */
export async function waitForEngine(onTick?: (secs: number) => void, timeoutSec = 90): Promise<void> {
  const e = await getEngine();
  const start = Date.now();
  for (;;) {
    try {
      const r = await fetch(e.url + "/api/health");
      if (r.ok) return;
    } catch {
      /* not up yet */
    }
    const secs = (Date.now() - start) / 1000;
    if (secs > timeoutSec) throw new Error("The analysis engine did not start.");
    onTick?.(secs);
    await new Promise((r) => setTimeout(r, 400));
  }
}

export async function logoUrl(ticker: string): Promise<string | null> {
  const e = await getEngine();
  const res = await fetch(`${e.url}/api/logo/${encodeURIComponent(ticker)}`, { headers: { "X-EP-Token": e.token } });
  if (!res.ok) return null;
  return URL.createObjectURL(await res.blob());
}

export async function openExternal(url: string) {
  if (isTauri()) {
    const { openUrl } = await import("@tauri-apps/plugin-opener");
    await openUrl(url);
  } else {
    window.open(url, "_blank", "noopener");
  }
}

/** Native folder picker (desktop app only). Returns null if cancelled. */
export async function pickFolder(title: string): Promise<string | null> {
  if (!isTauri()) return window.prompt(title + " (full path)") || null;
  const { open } = await import("@tauri-apps/plugin-dialog");
  const r = await open({ directory: true, multiple: false, title });
  return typeof r === "string" ? r : null;
}

/** Switch the app to a data folder (already populated by the engine) and restart. */
export async function useDataDir(path: string) {
  if (!isTauri()) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("use_data_dir", { path });
}

export async function revealFile(path: string) {
  if (isTauri()) {
    const { revealItemInDir } = await import("@tauri-apps/plugin-opener");
    await revealItemInDir(path);
  }
}

/** Native "open file" picker for a backup .zip (desktop app). Returns a path, or null if cancelled. */
export async function pickBackupFile(): Promise<string | null> {
  const { open } = await import("@tauri-apps/plugin-dialog");
  const r = await open({ multiple: false, title: "Choose an EarningsPulse backup", filters: [{ name: "EarningsPulse backup", extensions: ["zip"] }] });
  return typeof r === "string" ? r : null;
}

/** Text size: page zoom of the whole window, so charts and clicks stay aligned. */
export const TEXT_SCALES = [1, 1.15, 1.3, 1.5];
export async function applyTextScale(scale: number) {
  if (isTauri()) {
    try {
      const { getCurrentWebview } = await import("@tauri-apps/api/webview");
      await getCurrentWebview().setZoom(scale);
      return;
    } catch { /* fall through to CSS zoom */ }
  }
  (document.documentElement.style as any).zoom = String(scale);
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------- types
export type Settings = {
  sec_user_agent: string;
  sec_user_agent_valid: boolean;
  sec_name: string;
  sec_email: string;
  theme: "light" | "dark" | "system";
  active_model: string | null;
  data_dir: string;
  text_scale: number;
  tour_done: boolean;
  glass: "off" | "frosted" | "liquid";
  active_model_name: string | null;
  version: string;
  last_backup: number | null;
  welcome_done: boolean;
  alert_kinds: AlertKind[];
  whatsnew_seen: string | null;
  calendar: CalendarStatus;
  ai: AISettingsInfo;
};

export type AISettingsInfo = {
  engine: "off" | "apple" | "local" | "claude"; auto: boolean;
  claude: { has_key: boolean; key: string; model: string; models: { id: string; label: string; input: number; output: number }[] };
};
export type AIStatus = AISettingsInfo & {
  apple: { available: boolean; reason: string | null };
  local: { supported: boolean; reason: string | null; installed: boolean; size: number; name: string; license: string; page: string;
    download: { status: "downloading" | "verifying" | "done" | "error" | "cancelled" | null; done: number; total: number; error: string; rate: number } | null };
};
export type AIPoint = {
  text: string; signal: "positive" | "negative" | "neutral" | "watch"; sources?: string[]; title?: string;
  sentences?: { kind: "added" | "removed" | "reworded"; text: string; before?: string | null }[];
};
export type AISummary = {
  kind: "brief" | "changes" | "week"; created: number; checked: boolean; removed: string[]; cached?: boolean;
  headline?: string | null; headline_replaced?: boolean; points?: AIPoint[]; summary?: string | null; summary_replaced?: boolean;
  meta: { engine: "apple" | "local" | "claude"; label: string; seconds?: number; cost?: number | null; model?: string };
};

export type CalendarStatus = { has_key: boolean; key: string; companies: number; updated: number | null; error: string | null; horizon: string };

export type Highlight = { title: string; text: string; image?: string; image_tag?: string; image_url?: string; open?: string };
export type Notes = { version: string; date: string; title: string; summary: string; highlights: Highlight[]; improvements: string[]; fixes: string[] };
export type WhatsNewResponse = { current: string; seen: string | null; show: Notes[]; all: Notes[] };

export type UpdateInfo = {
  current: string; latest?: string; newer?: boolean; url?: string; download_url?: string;
  published?: string; notes?: string; error?: string; whatsnew?: Notes | null;
};

export type Company = { ticker: string; name: string; cik: string };

export type DownloadStatus = {
  status: "queued" | "downloading" | "verifying" | "installing" | "done" | "error" | "cancelled";
  progress: number;
  done: number;
  total: number;
  bytes_per_sec: number;
  eta_sec: number | null;
  error: string;
};

export type ModelInfo = {
  id: string;
  name: string;
  repo: string;
  tagline: string;
  best_for: string;
  description: string;
  license: string;
  paper: string;
  recommended: boolean;
  size_bytes: number;
  sentences_per_sec_ref: number;
  installed: boolean;
  custom?: boolean;
  sentences_per_sec?: number | null;
  agreement?: number | null;
  reference?: string | null;
  active: boolean;
  disk_bytes: number;
  download: DownloadStatus | null;
};

export type CustomJob = {
  id: string; status: "running" | "done" | "error"; stage: string; done: number; total: number; error: string; model_id: string | null;
  result: { name: string; sentences_per_sec: number; agreement: number | null; reference: string | null; samples: number } | null;
};

export type ModelsResponse = { models: ModelInfo[]; active: string | null; active_name: string };

export type JobStatus = { job_id: string; status: "running" | "done" | "error"; progress: number; message: string; error: string };

export type Insight = { area: string; text: string; signal: "positive" | "negative" | "neutral" };
export type Kpi = { name: string; value: string; delta: string; note?: string; help: string };
export type EvidenceDoc = {
  section: string;
  label: string;
  n_sentences: number;
  lm: Record<string, number | null>;
  model_score: number | null;
  top_positive: { text: string; score: number }[];
  top_negative: { text: string; score: number }[];
  source_url: string;
};

export type RedFlagPart = { key: string; name: string; meaning: string; value: number; contribution: number; assumed?: boolean; warning?: boolean };
export type RedFlagCheck = {
  available: boolean; reason?: string; score?: number; flag?: boolean; summary?: string; components?: RedFlagPart[];
  cutoff?: number; assumed?: string[]; zone?: "safe" | "grey" | "distress"; safe?: number; distress?: number;
  retained_earnings_missing?: boolean; threshold?: number;
};
export type RedFlags = {
  applicable: boolean; reason?: string; count: number; flags: string[];
  beneish: RedFlagCheck | null; altman: RedFlagCheck | null; accruals: RedFlagCheck | null;
  history?: { quarter: string; beneish: number | null; altman: number | null; accruals: number | null }[];
};

export type InsiderTrade = {
  date: string; code: string; kind: "buy" | "sell"; shares: number | null; price: number | null; value: number | null;
  owned_after: number | null; direct: boolean; security: string; planned: boolean; owner: string; role: string; url: string; filed: string;
};
type InsiderSide = { count: number; people: string[]; shares: number; value: number; planned_value: number };
export type InsiderData = {
  days: number; since: string; filings: number; truncated: boolean; errors: number; trades: InsiderTrade[]; routine: Record<string, number>;
  summary: { buys: InsiderSide; sells: InsiderSide; net_value: number; cluster_buying: boolean; last_buy: InsiderTrade | null;
    people: { owner: string; role: string; bought: number; sold: number; trades: number; last: string }[] };
};

export type Result = {
  company: Company & { industry?: string; financial?: boolean };
  latest: { label: string; period_end: string; form: string; filed: string };
  quarters: number;
  method: { model_id: string | null; model_name: string; used_model: boolean; dictionary_source: string };
  generated_at: string;
  kpis: Kpi[];
  sparks: Record<string, number[]>;
  verdict: { label: string; detail: string };
  insights: Insight[];
  charts: Record<string, { data: unknown[]; layout: Record<string, unknown> }>;
  table: Record<string, string>[];
  scorecard: { metric: string; value: string; score: number | null }[];
  fscore: { score: number; available: number; signals: { group: string; signal: string; pass: boolean | null }[] } | null;
  red_flags: RedFlags | null;
  insiders: InsiderData | null;
  evidence: { quarter: string; docs: EvidenceDoc[] }[];
  sources: { what: string; url: string }[];
  warnings: string[];
};

export type ChangeItem = {
  text: string; tags: string[]; tone: number | null; notable: boolean;
  before?: string; similarity?: number; ops?: [string, string][]; new_tags?: string[]; minor?: boolean;
};

export type ChangeOption = { quarter: string; form?: string; prev?: string | null; prev_form?: string | null; yoy?: string | null; yoy_form?: string | null };
type FilingRef = { label: string; form: string; filed: string; url: string };

export type ChangesResponse = {
  quarter: string; vs: "prev" | "yoy"; section: "mdna" | "risk"; section_name: string;
  available: boolean; note?: string; options: ChangeOption[];
  new_filing: FilingRef; old_filing?: FilingRef;
  counts: { new_total: number; old_total: number; unchanged: number; added: number; removed: number; reworded: number; minor: number; share_changed: number };
  summary: string; notes: string[]; model_name: string | null;
  added: ChangeItem[]; removed: ChangeItem[]; reworded: ChangeItem[];
};

export type Guide = {
  charts: Record<string, { title: string; what: string; read: string; good: string; terms?: string[] }>;
  glossary: Record<string, string>;
  kpi_help: Record<string, string>;
};

export type HistoryItem = {
  ticker: string; name: string; quarters: number; model_id: string | null; model_name: string; latest: string;
  verdict: string; health: number | null; tone: number | null; analysed_at: number;
};

export type Storage = { data_dir: string; sizes: { filings: number; models: number; summaries: number; logs: number } };

// ---- watchlist & alerts
export type AlertKind = "results" | "report" | "flag" | "news";
export type ItemLabel = { code: string; label: string };
export type FilingInfo = {
  form: string; accession: string; filed: string; period: string | null; url: string; kind: AlertKind;
  title?: string; items?: ItemLabel[]; important?: boolean; index_url?: string;
};

export type BatchState = { status: "queued" | "running" | "done" | "error"; job_id?: string; error?: string };

export type WatchItem = {
  ticker: string; name: string; cik: string; added_at: number; last_checked: number; error?: string;
  last_filing: FilingInfo | null; verdict: string | null; health: number | null; band: string | null; health_change: number | null;
  tone: number | null; tone_change: number | null; revenue: number | null; revenue_yoy: number | null; eps_yoy: number | null;
  gross_margin: number | null; fscore: number | null; latest: string | null; period_end: string | null;
  analysed_at: number | null; quarters: number | null; model_name: string | null; batch: BatchState | null;
  red_flags: number | null; red_flag_names: string[] | null; insider_buys: number | null; insider_sells: number | null;
  form?: string | null; filed?: string | null;
};

export type BatchSummary = { queued: number; running: number; done: number; errors: number };

export type WatchResponse = {
  items: WatchItem[]; checking: boolean; last_run: number | null; next_run: number | null; error: string; unread: number; batch: BatchSummary;
};

export type Alert = FilingInfo & {
  id: string; ticker: string; name: string; created_at: number; read: boolean;
  job_id: string | null; job_status: "running" | "done" | "error" | null;
  flags?: string[]; red_flags?: number | null; health?: number | null; health_change?: number | null;
  press_tone?: { tone: number; previous: number | null; previous_date: string | null; change: number | null;
    direction: "up" | "down" | "flat" | null; method: string; url: string; n_sentences: number } | null;
};

const sgn = (v: number) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(2);
/** "Press release tone +0.21, up from +0.10 last quarter." */
export function pressToneText(t: NonNullable<Alert["press_tone"]>): string {
  const base = `Press release tone ${sgn(t.tone)}`;
  if (t.previous == null || !t.direction) return base + ".";
  const how = t.direction === "up" ? "up from" : t.direction === "down" ? "down from" : "about the same as";
  return `${base}, ${how} ${sgn(t.previous)} in the previous release.`;
}

/** A macOS notification (in the app) or a browser notification (development). Fails silently. */
export async function notify(title: string, body: string) {
  try {
    if (isTauri()) {
      const n = await import("@tauri-apps/plugin-notification");
      let ok = await n.isPermissionGranted();
      if (!ok) ok = (await n.requestPermission()) === "granted";
      if (ok) n.sendNotification({ title, body });
    } else if ("Notification" in window) {
      if (Notification.permission === "default") await Notification.requestPermission();
      if (Notification.permission === "granted") new Notification(title, { body });
    }
  } catch {
    /* notifications are a nicety */
  }
}

const SUFFIXES = new Set(["inc", "inc.", "corp", "corp.", "corporation", "co", "co.", "company", "ltd", "ltd.", "plc", "llc", "holdings", "group", "the", "/de/", "/de"]);
const ACRONYMS = new Set(["NVIDIA", "IBM", "AMD", "AT&T", "3M", "UPS", "HP", "CVS", "PNC", "KLA"]);
/** "NVIDIA CORP" -> "NVIDIA", "COCA COLA CO" -> "Coca Cola", "Apple Inc." -> "Apple". */
export function shortName(name: string): string {
  const w = name.replace(/\s*\/\s*[A-Za-z]{2,3}\s*\/?\s*$/, "").replace(/,/g, " ").split(/\s+/).filter(Boolean);
  while (w.length > 1 && SUFFIXES.has(w[w.length - 1].toLowerCase())) w.pop();
  const out = w.join(" ");
  if (out === out.toUpperCase() && out.length > 4) return w.map((x) => (ACRONYMS.has(x) ? x : x[0] + x.slice(1).toLowerCase())).join(" ");
  return out || name;
}

export function alertText(a: Alert): string {
  const n = shortName(a.name), d = a.filed ? shortDate(a.filed) : "";
  if (a.kind === "results")
    return `${n} released quarterly results on ${d} (8-K).` + (a.press_tone ? " " + pressToneText(a.press_tone) : "");
  if (a.kind === "news")
    return `${n} filed an 8-K on ${d}: ${(a.title || "company announcement").toLowerCase()}.` +
      ((a.items?.length ?? 0) > 1 ? ` It also covers: ${a.items!.slice(1).map((i) => i.label.toLowerCase()).join(", ")}.` : "");
  if (a.kind === "flag")
    return `${n}'s latest analysis${a.period ? ` (${a.period})` : ""} raised ${a.flags?.length === 1 ? "a new red flag" : "new red flags"}: ${(a.flags ?? []).join(", ")}.`;
  return `${n} filed its ${a.form === "10-K" ? "annual report (10-K)" : "quarterly report (10-Q)"} on ${d}.`;
}

/** Short title for an alert, e.g. "Results are out", "Director or officer change". */
export function alertTitle(a: Alert): string {
  if (a.kind === "results") return "Results are out";
  if (a.kind === "news") return a.title || "Company announcement";
  if (a.kind === "flag") return a.flags?.length === 1 ? "A new red flag" : "New red flags";
  return a.job_status === "done" ? `${a.form === "10-K" ? "Annual" : "Quarterly"} report analysed` : `New ${a.form === "10-K" ? "annual" : "quarterly"} report`;
}

export const ALERT_KIND_LABEL: Record<AlertKind, string> = { results: "Results", report: "Reports", flag: "Red flags", news: "News" };

// ---- today, news, discover (v0.8)
export type TodayCompany = WatchItem & { name_short: string; sentence: string | null };
export type Expected = {
  date: string; basis: string; from: string | null; confidence: "confirmed" | "high" | "medium" | "low";
  source?: string; time?: string | null; fiscal_end?: string | null;
};
/** "Thu 28 Jan, after market close" style note for a confirmed date. */
export function whenOfDay(t?: string | null): string {
  if (!t) return "";
  const s = t.toLowerCase();
  return s.includes("pre") || s.includes("before") ? "before the market opens" : s.includes("post") || s.includes("after") ? "after the market closes" : "";
}
export type NewsItem = {
  date: string; accession: string; url: string; title: string; main_item: string | null; items: ItemLabel[];
  important: boolean; results: boolean; headline: string | null; document_url: string | null; tone: number | null;
};
export type TodayResponse = {
  date: string; headline: string | null; lede: string; unread: number; has_identity: boolean;
  pulse: { average_health: number | null; improving: number; steady: number; worse: number; red_flags: number; flagged_companies: number; companies: number; analysed: number };
  latest: TodayCompany | null; companies: TodayCompany[];
  soon: ({ ticker: string; name: string } & Expected)[];
  news: ({ ticker: string; name: string } & NewsItem)[];
};
export type NewsResponse = {
  ticker: string; name: string; items: NewsItem[]; expected: Expected | null;
  results_tone: { date: string; tone: number }[]; method: string;
};
export type LeaderItem = { rank: number; cik: string; ticker: string; name: string; value: number; revenue?: number; margin?: number; net_income?: number };
export type LeadersResponse = { metric: "growth" | "margin" | "profit"; label: string; universe: "large" | "all"; period: string; compared_with: string; companies_ranked: number; items: LeaderItem[] };
export type JustFiled = { ticker: string | null; name: string; form: string; kind: string; time: string | null; url: string | null; cik: string; items?: ItemLabel[] };
export type WeekDay = { date: string; weekday: string; confirmed?: boolean;
  companies: { ticker: string; name: string; form: string | null; last_year: string | null; confirmed?: boolean; time?: string | null }[] };

/** "8 Dec" / "Thu 10 Dec" from an ISO date, in the user's locale order. */
export function shortDate(iso: string, weekday = false): string {
  const d = new Date(iso.slice(0, 10) + "T12:00:00");
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(weekday ? { weekday: "short" } : {}) });
}

// ---- compare
export type CompareCompany = {
  ticker: string; name: string; latest: string; calendar_quarter: string; form: string; filed: string;
  verdict: string | null; health: number | null; model_name: string; fiscal_year_end: string;
};
export type CompareResult = {
  companies: CompareCompany[];
  charts: Record<string, { data: unknown[]; layout: Record<string, unknown> }>;
  table: { key: string; label: string; higher_is_better: boolean; values: { value: number | null; text: string; best: boolean }[] }[];
  notes: string[]; job_ids: Record<string, string>;
};
