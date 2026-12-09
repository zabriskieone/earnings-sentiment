import { isWeb } from "./webstore";
import { downloadHref } from "./MacDownload";
import { useCallback, useEffect, useState } from "react";
import { api, type AIStatus, type AISummary, type Settings } from "./api";
import { Icon } from "./components";

// 0.9: AI summaries. The engine writes them (Apple Intelligence, an open model on this Mac, or Claude with
// the user's key) from facts it already computed, and checks every number before they're shown here.

const SIGNAL: Record<string, { mark: string; cls: string }> = {
  positive: { mark: "▲", cls: "up" }, negative: { mark: "▼", cls: "down" }, watch: { mark: "!", cls: "warn" }, neutral: { mark: "●", cls: "flat" },
};

function Spark() {
  return <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden><path d="M12 2l2.2 6.6L21 11l-6.8 2.4L12 20l-2.2-6.6L3 11l6.8-2.4z" /></svg>;
}

function engineLabel(s: AISummary | null, fallback: string): string {
  const m = s?.meta;
  if (!m) return fallback;
  const where = m.engine === "claude" ? `by ${m.label}` : m.engine === "apple" ? "on this Mac by Apple Intelligence" : "on this Mac by Phi-4-mini";
  return `Written ${where}${m.seconds != null ? ` · ${m.seconds < 1 ? "<1" : Math.round(m.seconds)} s` : ""}${m.cost != null ? ` · ${m.cost < 0.01 ? "<1¢" : `${Math.round(m.cost * 100)}¢`}` : ""}`;
}

function costHint(st: AIStatus | null): string {
  if (!st) return "";
  if (st.engine === "apple") return "Apple Intelligence · free, on this Mac";
  if (st.engine === "local") return "Phi-4-mini · free, on this Mac";
  if (st.engine === "claude") {
    const m = st.claude.models.find((x) => x.id === st.claude.model);
    const est = m ? (12000 * m.input + 900 * m.output) / 1e6 : null;  // a typical brief: ~12k tokens in, ~900 out
    return `${m?.label ?? "Claude"} · about ${est == null ? "?" : est < 0.01 ? "under 1¢" : `${Math.round(est * 100)}¢`}`;
  }
  return "";
}

/** Shared state for one summary: cached copy on open, generate on request. */
function useSummary(load: () => Promise<{ summary: AISummary | null; engine: string }>, make: (force: boolean) => Promise<{ summary: AISummary }>, deps: unknown[]) {
  const [st, setSt] = useState<AIStatus | null>(null);
  const [summary, setSummary] = useState<AISummary | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    setSummary(null); setErr("");
    api<AIStatus>("/api/ai").then((s) => { if (live) setSt(s); }).catch(() => {});
    load().then((r) => { if (live) setSummary(r.summary); }).catch(() => {});
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  const run = useCallback(async (force = false) => {
    setBusy(true); setErr("");
    try { setSummary((await make(force)).summary); } catch (e: any) { setErr(String(e.message || e)); }
    setBusy(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { st, summary, busy, err, run };
}

function Off({ goSettings, what }: { goSettings: () => void; what: string }) {
  if (isWeb) {
    return (
      <div className="ai-card ai-off">
        <span className="ai-tag"><Spark /> AI summaries</span>
        <span className="muted">Get {what} written in plain English in the free Mac app, privately on your Mac with Apple Intelligence or an open model.</span>
        <a className="btn small" href={downloadHref("arm64")}>Download for Mac</a>
      </div>
    );
  }
  return (
    <div className="ai-card ai-off">
      <span className="ai-tag"><Spark /> AI summaries</span>
      <span className="muted">Get {what} written in plain English, free on this Mac with Apple Intelligence or an open model, or with Claude using your own key.</span>
      <button className="btn small" onClick={goSettings}>Turn on in Settings</button>
    </div>
  );
}

function Footer({ s, run, busy }: { s: AISummary; run: (f: boolean) => void; busy: boolean }) {
  return (
    <div className="ai-foot">
      <span className={s.removed.length || s.headline_replaced ? "warnline" : "okline"}>
        <Icon name="check" size={14} />
        {s.removed.length ? `Numbers checked: ${s.removed.length} that didn't match the filing ${s.removed.length === 1 ? "was" : "were"} left out` : "Every number checked against the filing"}
      </span>
      <span className="muted small">{engineLabel(s, "")} · AI can make mistakes; the tabs show the evidence. Not investment advice.</span>
      <button className="btn ghost small" onClick={() => run(true)} disabled={busy}><Icon name="refresh" size={13} /> {busy ? "Writing…" : "Rewrite"}</button>
    </div>
  );
}

function Ask({ st, busy, err, run, label }: { st: AIStatus | null; busy: boolean; err: string; run: (f: boolean) => void; label: string }) {
  return (
    <div className="ai-card ai-ask">
      <div className="row between-x wrap">
        <span className="ai-tag"><Spark /> {label}</span>
        <button className="btn primary small" onClick={() => run(false)} disabled={busy}>
          {busy ? <><span className="spinner" /> Writing…</> : <><Spark /> Write it</>}</button>
      </div>
      <span className="muted small">{busy && st?.engine !== "claude" ? "Running on this Mac; this can take up to a minute." : costHint(st)}</span>
      {err && <p className="error small">{err}</p>}
    </div>
  );
}

// ---------------------------------------------------------------- Overview: "In brief"
export function InBrief({ jobId, goSettings }: { jobId: string; goSettings: () => void }) {
  const { st, summary, busy, err, run } = useSummary(
    () => api(`/api/analyses/${jobId}/ai?kind=brief`),
    (force) => api(`/api/analyses/${jobId}/ai`, { method: "POST", body: JSON.stringify({ kind: "brief", force }) }), [jobId]);
  if (st?.engine === "off") return <Off goSettings={goSettings} what="a short brief of every quarter" />;
  if (!summary) return st ? <Ask st={st} busy={busy} err={err} run={run} label="In brief" /> : null;
  return (
    <div className="ai-card">
      <span className="ai-tag"><Spark /> In brief</span>
      {summary.headline && <p className="ai-headline">{summary.headline}</p>}
      <ul className="ai-list">
        {(summary.points ?? []).map((p, i) => (
          <li key={i}><span className={`ai-dot ${SIGNAL[p.signal]?.cls ?? "flat"}`}>{SIGNAL[p.signal]?.mark ?? "●"}</span>
            <span>{p.text} {(p.sources ?? []).map((s) => <span key={s} className="ai-src">{s}</span>)}</span></li>))}
      </ul>
      {err && <p className="error small">{err}</p>}
      <Footer s={summary} run={run} busy={busy} />
    </div>
  );
}

// ---------------------------------------------------------------- Changes tab: "What changed, in short"
export function ChangesBrief({ jobId, quarter, vs, section, goSettings }: { jobId: string; quarter: string; vs: string; section: string; goSettings: () => void }) {
  const body = { kind: "changes", quarter, vs, section };
  const { st, summary, busy, err, run } = useSummary(
    () => api(`/api/analyses/${jobId}/ai?kind=changes&quarter=${encodeURIComponent(quarter)}&vs=${vs}&section=${section}`),
    (force) => api(`/api/analyses/${jobId}/ai`, { method: "POST", body: JSON.stringify({ ...body, force }) }), [jobId, quarter, vs, section]);
  if (st?.engine === "off") return <Off goSettings={goSettings} what="what changed in the text" />;
  if (!summary) return st ? <Ask st={st} busy={busy} err={err} run={run} label="What changed, in short" /> : null;
  return (
    <div className="ai-card">
      <span className="ai-tag"><Spark /> What changed, in short</span>
      {summary.headline && <p className="ai-headline">{summary.headline}</p>}
      <div className="ai-themes">
        {(summary.points ?? []).map((p, i) => (
          <div key={i} className="ai-theme">
            <b><span className={`ai-dot ${SIGNAL[p.signal]?.cls ?? "flat"}`}>{SIGNAL[p.signal]?.mark ?? "●"}</span> {p.title}</b>
            <span>{p.text}</span>
            {(p.sentences ?? []).map((q, j) => (
              <span key={j} className={`ai-quote ${q.kind}`}>{q.kind === "removed" ? "Removed: " : q.kind === "reworded" ? "Now: " : ""}“{q.text}”
                {q.kind === "reworded" && q.before ? <span className="muted"> Before: “{q.before}”</span> : null}</span>))}
          </div>
        ))}
      </div>
      {err && <p className="error small">{err}</p>}
      <Footer s={summary} run={run} busy={busy} />
    </div>
  );
}

// ---------------------------------------------------------------- Today: "Your week in brief"
export function WeekBrief({ version }: { version: number }) {
  const { st, summary, busy, err, run } = useSummary(
    () => api("/api/today/ai"), (force) => api("/api/today/ai", { method: "POST", body: JSON.stringify({ force }) }), [version]);
  if (!st || st.engine === "off") return null;
  if (!summary?.summary) {
    return (
      <div className="ai-card ai-ask row between-x wrap">
        <span className="col"><span className="ai-tag"><Spark /> Your week in brief</span><span className="muted small">{costHint(st)}</span></span>
        <button className="btn small" onClick={() => run(false)} disabled={busy}>{busy ? <><span className="spinner" /> Writing…</> : "Write it"}</button>
        {err && <p className="error small" style={{ flexBasis: "100%" }}>{err}</p>}
      </div>
    );
  }
  return (
    <div className="ai-card">
      <div className="row between-x"><span className="ai-tag"><Spark /> Your week in brief</span><span className="muted small">{engineLabel(summary, "")}</span></div>
      <p className="ai-para">{summary.summary}</p>
      {err && <p className="error small">{err}</p>}
      <div className="row between-x"><span className={summary.removed.length ? "warnline" : "okline"}><Icon name="check" size={14} /> {
        summary.summary_replaced ? "The AI's numbers didn't match, so this is EarningsPulse's own summary. Try Rewrite."
          : summary.removed.length ? `Numbers checked: ${summary.removed.length === 1 ? "a sentence" : "sentences"} that didn't match ${summary.removed.length === 1 ? "was" : "were"} left out`
          : "Every number checked"}</span>
        <button className="btn ghost small" onClick={() => run(true)} disabled={busy}><Icon name="refresh" size={13} /> {busy ? "Writing…" : "Rewrite"}</button></div>
    </div>
  );
}

// ---------------------------------------------------------------- Settings → AI summaries
export function AISettings({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  const [st, setSt] = useState<AIStatus | null>(null);
  const [key, setKey] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const reload = useCallback(() => api<AIStatus>("/api/ai").then(setSt).catch(() => {}), []);
  useEffect(() => { reload(); }, [reload]);
  // follow a download while it runs
  useEffect(() => {
    if (!st?.local.download || !["downloading", "verifying"].includes(st.local.download.status ?? "")) return;
    const t = window.setTimeout(reload, 1000);
    return () => window.clearTimeout(t);
  }, [st, reload]);
  const save = async (body: Record<string, unknown>, ok?: string) => {
    setMsg(null);
    try { onSaved(await api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify(body) })); await reload(); if (ok) setMsg({ ok: true, text: ok }); }
    catch (e: any) { setMsg({ ok: false, text: String(e.message || e) }); }
  };
  if (!st) return <div className="card setting"><p className="muted">Loading…</p></div>;
  const eng = st.engine;
  const dl = st.local.download;
  const pick = (id: string, disabled = false) => (
    <button className={`radio${eng === id ? " on" : ""}`} role="radio" aria-checked={eng === id} disabled={disabled} onClick={() => save({ ai_engine: id })} aria-label={id} />);
  return (
    <>
      <div className="card setting">
        <div className="card-head"><h3>AI summaries</h3><span className="pill accent">New in 0.9</span></div>
        <p className="muted">A short, plain-English brief at the top of every company, a summary of what changed in its text, and a weekly
          brief on Today. The AI only sees the numbers EarningsPulse already worked out and a few sentences from the filing, and every
          number it writes is checked against them before you see it.</p>
        <div className="engines" role="radiogroup" aria-label="Who writes AI summaries">
          <div className={`eng${eng === "off" ? " on" : ""}`}>
            <div className="row">{pick("off")}<b>Off</b><span className="muted small">No AI summaries</span></div>
          </div>
          <div className={`eng${eng === "apple" ? " on" : ""}`}>
            <div className="row">{pick("apple", !st.apple.available && eng !== "apple")}<b>Apple Intelligence</b>
              {st.apple.available ? <span className="pill up">Ready on this Mac</span> : <span className="pill">Not available</span>}
              <span className="pill" style={{ marginLeft: "auto" }}>Free · private · offline</span></div>
            <span className="muted small eng-note">{st.apple.available ? "Apple's built-in model. Nothing leaves your Mac and there's nothing to download." : st.apple.reason}</span>
          </div>
          <div className={`eng${eng === "local" ? " on" : ""}`}>
            <div className="row">{pick("local", !st.local.supported || (!st.local.installed && eng !== "local"))}<b>Open model on this Mac</b>
              <span className="pill">{st.local.name} · {(st.local.size / 1e9).toFixed(1)} GB</span>
              <span className="pill" style={{ marginLeft: "auto" }}>Free · private · offline</span></div>
            <span className="muted small eng-note">{st.local.supported
              ? <>Microsoft's small open model ({st.local.license} licence), downloaded once. Slower than Apple Intelligence: often 20–60 seconds a summary.</>
              : st.local.reason}</span>
            {st.local.supported && (
              <div className="row eng-note">
                {st.local.installed ? <>
                  <span className="ok small"><Icon name="check" size={13} /> Downloaded</span>
                  <button className="btn ghost small danger" onClick={() => api("/api/ai/local", { method: "DELETE" }).then(reload)}><Icon name="trash" size={13} /> Remove</button>
                </> : dl && ["downloading", "verifying"].includes(dl.status ?? "") ? <>
                  <div className="bar" style={{ flex: 1 }}><div style={{ width: `${(dl.done / (dl.total || 1)) * 100}%` }} /></div>
                  <span className="muted small">{dl.status === "verifying" ? "Checking…" : `${(dl.done / 1e9).toFixed(2)} of ${(dl.total / 1e9).toFixed(1)} GB`}</span>
                  <button className="btn ghost small" onClick={() => api("/api/ai/local/download", { method: "DELETE" }).then(reload)}>Cancel</button>
                </> : <>
                  <button className="btn small" onClick={() => api("/api/ai/local/download", { method: "POST" }).then(reload).catch((e) => setMsg({ ok: false, text: String(e.message || e) }))}>
                    <Icon name="download" size={13} /> Download {(st.local.size / 1e9).toFixed(1)} GB</button>
                  {dl?.status === "error" && <span className="error small">{dl.error}</span>}
                </>}
              </div>
            )}
          </div>
          <div className={`eng${eng === "claude" ? " on" : ""}`}>
            <div className="row">{pick("claude", !st.claude.has_key && eng !== "claude")}<b>Claude by Anthropic</b>
              <span className="pill">Your own API key</span>
              <span className="pill warn" style={{ marginLeft: "auto" }}>Best writing · pay per use</span></div>
            <span className="muted small eng-note">The numbers and filing sentences are sent to Anthropic to write each summary, and Anthropic bills
              your key per use: roughly {costHint({ ...st, engine: "claude" }).split("about ")[1] ?? "a few cents"} a brief with the model below (an estimate).</span>
            <div className="row eng-note">
              {st.claude.has_key ? <>
                <span className="small">Key {st.claude.key}</span>
                <button className="btn ghost small danger" onClick={() => save({ anthropic_key: "", ...(eng === "claude" ? { ai_engine: "off" } : {}) }, "Key removed.")}><Icon name="trash" size={13} /> Remove key</button>
              </> : <>
                <input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste your Anthropic API key (sk-ant-…)" aria-label="Anthropic API key"
                  autoComplete="off" spellCheck={false} className="key-input" onKeyDown={(e) => { if (e.key === "Enter" && key.trim()) save({ anthropic_key: key.trim() }, "Key saved.").then(() => setKey("")); }} />
                <button className="btn small" disabled={!key.trim()} onClick={() => save({ anthropic_key: key.trim() }, "Key saved.").then(() => setKey(""))}>Save key</button>
              </>}
              <select value={st.claude.model} onChange={(e) => save({ claude_model: e.target.value })} aria-label="Claude model">
                {st.claude.models.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
              </select>
            </div>
            <span className="muted small eng-note">Get a key at console.anthropic.com. It stays on this Mac (not in backups or diagnostics) and is sent only to Anthropic.</span>
          </div>
        </div>
        {msg && <p className={msg.ok ? "ok small" : "error small"}>{msg.text}</p>}
      </div>
      <div className="card setting row between-x">
        <span className="col"><b>Write a brief automatically</b><span className="muted small">When a new quarterly report is analysed for a company you follow.
          {eng === "claude" ? " Each one is billed to your Anthropic key." : ""}</span></span>
        <div className="segmented compact" role="group" aria-label="Write automatically">
          <button className={st.auto ? "on" : ""} onClick={() => save({ ai_auto: true })}>On</button>
          <button className={!st.auto ? "on" : ""} onClick={() => save({ ai_auto: false })}>Off</button>
        </div>
      </div>
      {settings ? null : null}
    </>
  );
}
