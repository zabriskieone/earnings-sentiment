import { useCallback, useEffect, useState } from "react";
import { api, isTauri, openExternal, pickFolder, type CustomJob, type ModelInfo, type ModelsResponse } from "./api";
import { Icon, fmtBytes, fmtEta } from "./components";

export default function Models({ onChange }: { onChange?: () => void }) {
  const [data, setData] = useState<ModelsResponse | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"catalogue" | "add">("catalogue");

  const refresh = useCallback(() => api<ModelsResponse>("/api/models").then(setData).catch((e) => setError(e.message)), []);
  useEffect(() => { refresh(); }, [refresh]);

  // poll while anything is downloading
  const busy = data?.models.some((m) => m.download && ["queued", "downloading", "verifying", "installing"].includes(m.download.status));
  useEffect(() => {
    if (!busy) return;
    const t = window.setInterval(refresh, 500);
    return () => window.clearInterval(t);
  }, [busy, refresh]);

  const act = async (path: string, method = "POST") => {
    setError("");
    try {
      const r = await api<any>(path, { method });
      if (r && r.models) setData(r);
      else await refresh();
      onChange?.();
    } catch (e: any) {
      setError(e.message);
    }
  };

  const maxSpeed = Math.max(1, ...(data?.models.map((m) => m.sentences_per_sec_ref || 0) ?? [1]));

  return (
    <div className="page">
      <div className="page-head">
        <h2>Tone models</h2>
        <p className="muted">Models read every sentence of the MD&amp;A and press release and rate it positive, negative or neutral.
          They run entirely on your Mac; nothing you analyze leaves your computer. Download one or more, then choose your default.</p>
      </div>
      <div className="segmented model-tabs" role="tablist">
        <button role="tab" aria-selected={tab === "catalogue"} className={tab === "catalogue" ? "on" : ""} onClick={() => setTab("catalogue")}>Catalogue</button>
        <button role="tab" aria-selected={tab === "add"} className={tab === "add" ? "on" : ""} onClick={() => setTab("add")}><Icon name="plus" size={14} /> Add your own</button>
      </div>
      {error && <div className="card error">{error}</div>}

      {tab === "add" && <AddModel onAdded={async (id) => { await refresh(); onChange?.(); setTab("catalogue"); if (id) await act(`/api/models/${id}/activate`); }} onDone={refresh} />}

      {tab === "catalogue" && <>
      <div className="models">
        <div className={`card model ${!data?.active ? "active" : ""}`}>
          <div className="model-top">
            <div className="model-icon dict"><Icon name="guide" /></div>
            <div className="model-title"><h3>Finance dictionary</h3><span className="muted">Loughran-McDonald word lists</span></div>
            {!data?.active ? <span className="badge on"><Icon name="check" size={13} /> Default</span> : <span className="badge">Built in</span>}
          </div>
          <p>Counts positive, negative, uncertain and legal words using lists built for financial filings. Always on: it powers the
            uncertainty and risk measures even when an AI model is selected.</p>
          <div className="model-meta"><span>No download</span><span>Instant</span></div>
          <div className="model-actions">
            {data?.active && <button className="btn" onClick={() => act("/api/models/dictionary/activate")}>Use dictionary only</button>}
          </div>
        </div>

        {data?.models.map((m) => <ModelCard key={m.id} m={m} maxSpeed={maxSpeed} act={act} />)}

        <div className="card model soon">
          <div className="model-top">
            <div className="model-icon"><Icon name="spark" /></div>
            <div className="model-title"><h3>Local AI summaries</h3><span className="muted">Planned for Phase 2</span></div>
            <span className="badge">Phase 2</span>
          </div>
          <p>An optional small language model (about 2-5 GB) that writes a plain-English “what changed this quarter” brief,
            fully offline. It will only use the figures and sentences EarningsPulse has already extracted, cite where each point
            comes from, and be checked so every number it writes matches the data.</p>
          <div className="model-meta"><span>Will appear here as a download, like the tone models</span></div>
        </div>
      </div>
      <p className="muted small" style={{ marginTop: 14 }}>* Speed measured on a standard 4-core CPU when the models were built;
        Apple silicon Macs are usually faster. Scores from different models are not directly comparable: compare each model with its own history.</p>
      </>}
    </div>
  );
}

const NEW_MODELS = new Set(["deberta-fin-news", "deberta-finance"]);

const SOURCES = [
  { id: "hf", name: "Hugging Face model", sub: "A model name, e.g. owner/model-name", field: "Model name on Hugging Face", ph: "owner/model-name" },
  { id: "folder", name: "Folder on this Mac", sub: "model.onnx, tokenizer.json and config.json", field: "Folder", ph: "/Users/you/Models/my-model" },
  { id: "url", name: "Download link", sub: "A .zip with the same three files", field: "Link to a .zip", ph: "https://…/model.zip" },
] as const;

/** Bring your own model: fetch, check labels and inputs, measure speed, compare with the active model, then add. */
function AddModel({ onAdded, onDone }: { onAdded: (id: string | null) => void; onDone: () => void }) {
  const [src, setSrc] = useState<(typeof SOURCES)[number]["id"]>("hf");
  const [value, setValue] = useState("");
  const [name, setName] = useState("");
  const [job, setJob] = useState<CustomJob | null>(null);
  const [err, setErr] = useState("");
  const cur = SOURCES.find((x) => x.id === src)!;
  const running = job?.status === "running";

  useEffect(() => {
    if (!job || job.status !== "running") return;
    const t = window.setInterval(async () => {
      try {
        const j = await api<CustomJob>(`/api/models/custom/${job.id}`);
        setJob(j);
        if (j.status !== "running") onDone();
      } catch (e: any) { setErr(e.message); }
    }, 500);
    return () => window.clearInterval(t);
  }, [job, onDone]);

  const start = async () => {
    setErr(""); setJob(null);
    try { setJob(await api<CustomJob>("/api/models/custom", { method: "POST", body: JSON.stringify({ source: src, value, name: name || null }) })); }
    catch (e: any) { setErr(e.message); }
  };
  const choose = async () => { const f = await pickFolder("Choose the folder with model.onnx, tokenizer.json and config.json"); if (f) setValue(f); };
  const checks = [
    ["It is a sentiment model", "Its labels map to positive, negative and neutral."],
    ["It runs on this Mac", "ONNX format: a graph and weights, no code from its author. Nothing is sent anywhere afterwards."],
    ["Speed", "Sentences per second, measured here."],
    ["Agreement", "It and your active model score the same 20 sample sentences, so you see how differently it reads tone."],
  ];

  return (
    <div className="add-model">
      <div className="add-sources" role="radiogroup" aria-label="Where is the model?">
        <b>Where is the model?</b>
        {SOURCES.map((x) => (
          <button key={x.id} role="radio" aria-checked={src === x.id} className={`src${src === x.id ? " on" : ""}`} onClick={() => { setSrc(x.id); setValue(""); }}>
            <b>{x.name}</b><span className="muted small">{x.sub}</span>
          </button>
        ))}
      </div>
      <div className="card add-form">
        <label className="form-field"><span>{cur.field}</span>
          <div className="row">
            <input className="input" value={value} placeholder={cur.ph} onChange={(e) => setValue(e.target.value)} disabled={running} />
            {src === "folder" && isTauri() && <button className="btn ghost" onClick={choose} disabled={running}>Choose…</button>}
          </div>
        </label>
        <label className="form-field"><span>Name in the app (optional)</span>
          <input className="input" value={name} placeholder="e.g. My finance model" onChange={(e) => setName(e.target.value)} disabled={running} />
        </label>
        <b className="small">Before it can be used, EarningsPulse checks:</b>
        <ul className="checks">
          {checks.map(([k, v]) => <li key={k}><Icon name="check" size={14} /><span><b>{k}</b><span className="muted small">{v}</span></span></li>)}
        </ul>
        {src === "hf" && <p className="muted small">The model must include an ONNX version (many only have PyTorch weights). If it doesn't, convert it on a computer
          with Python using <code>optimum-cli export onnx --model owner/model-name out/</code> and add the <code>out</code> folder instead.</p>}
        {job && job.status === "running" && (
          <div className="dl">
            <div className="progress-head"><span>{job.stage}{job.total ? ` · ${fmtBytes(job.done)} of ${fmtBytes(job.total)}` : ""}</span></div>
            <div className="bar"><div style={{ width: `${job.total ? Math.max(3, (job.done / job.total) * 100) : 30}%` }} className={job.total ? "" : "indeterminate"} /></div>
          </div>
        )}
        {job?.status === "error" && <div className="callout error-callout" role="alert"><Icon name="help" size={16} /> {job.error}</div>}
        {err && <div className="callout error-callout" role="alert"><Icon name="help" size={16} /> {err}</div>}
        {job?.status === "done" && job.result && (
          <div className="callout ok-callout" role="status"><Icon name="check" size={16} />
            <div><b>{job.result.name} was added.</b> It reads {Math.round(job.result.sentences_per_sec)} sentences per second on this Mac
              {job.result.agreement != null ? <> and agreed with {job.result.reference} on {Math.round(job.result.agreement * 100)}% of {job.result.samples} sample sentences.</> : "."}
              <div className="row" style={{ marginTop: 8 }}>
                <button className="btn primary small" onClick={() => onAdded(job.model_id)}>Make it the default</button>
                <button className="btn ghost small" onClick={() => onAdded(null)}>See it in the catalogue</button>
              </div></div>
          </div>
        )}
        <div className="row">
          <button className="btn primary" onClick={start} disabled={running || !value.trim()}>{running ? "Checking…" : "Test and add"}</button>
          {running && job && <button className="btn ghost" onClick={() => api(`/api/models/custom/${job.id}`, { method: "DELETE" })}>Cancel</button>}
        </div>
      </div>
    </div>
  );
}

function ModelCard({ m, maxSpeed, act }: { m: ModelInfo; maxSpeed: number; act: (p: string, method?: string) => void }) {
  const d = m.download;
  const active = d && ["queued", "downloading", "verifying", "installing"].includes(d.status);
  const speed = m.custom ? m.sentences_per_sec || 0 : m.sentences_per_sec_ref || 0;
  const speedPct = Math.min(100, Math.round((speed / maxSpeed) * 100));
  const isNew = NEW_MODELS.has(m.id);
  return (
    <div className={`card model ${m.active ? "active" : ""}`}>
      <div className="model-top">
        <div className="model-icon"><Icon name={m.id.startsWith("distil") ? "bolt" : "models"} /></div>
        <div className="model-title"><h3>{m.name}</h3><span className="muted">{m.tagline}</span></div>
        {m.active ? <span className="badge on"><Icon name="check" size={13} /> Default</span>
          : m.custom ? <span className="badge">Added by you</span>
          : m.recommended && !m.installed ? <span className="badge rec">Recommended</span>
          : m.installed ? <span className="badge">Downloaded</span>
          : isNew ? <span className="badge new">New</span> : null}
      </div>
      {m.description && <p>{m.description}</p>}
      {m.custom && <p>{m.agreement != null ? <>Agreed with {m.reference} on <b>{Math.round(m.agreement * 100)}%</b> of {20} sample sentences.</> : "Not compared with another model (none was installed when it was added)."}</p>}
      {speed > 0 && <div className="meter"><span>Speed</span><div className="track"><div style={{ width: `${speedPct}%` }} /></div><span className="muted">{Math.round(speed)} sentences/s{m.custom ? " on this Mac" : "*"}</span></div>}
      <div className="model-meta">
        {m.best_for && <span><b>{m.custom ? "Source:" : "Best for:"}</b> {m.best_for}</span>}
        {(m.installed || m.size_bytes) ? <span>{fmtBytes(m.installed ? m.disk_bytes : m.size_bytes)}{m.installed ? " on disk" : " download"}</span> : null}
        {m.repo && <button className="link-btn" onClick={() => openExternal(`https://huggingface.co/${m.repo}`)}>Model card <Icon name="external" size={12} /></button>}
      </div>

      {active && d && (
        <div className="dl">
          <div className="progress-head">
            <span>{d.status === "downloading" ? `Downloading ${fmtBytes(d.done)} of ${fmtBytes(d.total)}` : d.status === "verifying" ? "Verifying checksum…" : d.status === "installing" ? "Installing…" : "Starting…"}</span>
            <span>{d.status === "downloading" ? `${(d.bytes_per_sec / 1e6).toFixed(1)} MB/s · ${fmtEta(d.eta_sec)}` : ""}</span>
          </div>
          <div className="bar"><div style={{ width: `${Math.max(2, d.progress * 100)}%` }} /></div>
        </div>
      )}
      {d?.status === "error" && <div className="error small">Download failed: {d.error}</div>}

      <div className="model-actions">
        {!m.installed && !active && !m.custom && <button className="btn primary" onClick={() => act(`/api/models/${m.id}/download`)}><Icon name="download" size={15} /> Download</button>}
        {active && <button className="btn" onClick={() => act(`/api/models/${m.id}/download`, "DELETE")}><Icon name="x" size={14} /> Cancel</button>}
        {m.installed && !m.active && <button className="btn primary" onClick={() => act(`/api/models/${m.id}/activate`)}>Make default</button>}
        {m.installed && <button className="btn ghost danger" onClick={() => act(`/api/models/${m.id}`, "DELETE")}><Icon name="trash" size={14} /> Delete</button>}
      </div>
    </div>
  );
}
