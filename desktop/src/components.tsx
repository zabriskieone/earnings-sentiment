import { useEffect, useRef, useState, type ReactNode } from "react";
import { logoUrl, type Guide } from "./api";

// ---------------------------------------------------------------- Plotly chart (figure JSON from the engine)
type Figure = { data: unknown[]; layout: Record<string, unknown> };

let plotlyPromise: Promise<any> | null = null;
const loadPlotly = () => (plotlyPromise ??= import("plotly.js-basic-dist-min").then((m: any) => m.default ?? m));

export type Headline = { x: string[]; keepLegend?: boolean; items: { name: string; color: string | null; values: string[] }[] };

/**
 * Bars spring up from zero the first time a chart scrolls into view, and again when a bar is clicked.
 * The axis range is fixed first so the bars grow into their final scale. Skipped with Reduce motion.
 */
function springBars(Plotly: any, el: any): (() => void) | null {
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return null;
  const bars = (el._fullData || []).filter((t: any) => t.type === "bar" && t.visible === true);
  if (!bars.length || !el._fullLayout) return null;
  const horiz = bars[0].orientation === "h";
  const key = horiz ? "x" : "y", ax = horiz ? "xaxis" : "yaxis";
  const idx = bars.map((t: any) => t.index);
  const real = bars.map((t: any) => Array.from(t[key] || [], (v: any) => (v == null || Number.isNaN(+v) ? null : +v)));
  const zeros = real.map((a: any[]) => a.map((v) => (v == null ? null : 0)));
  const range = (el._fullLayout[ax]?.range || []).slice();
  let running = false;
  const toZero = async () => {
    // pass the height along: a relayout with autosize on would otherwise re-measure and shrink the chart
    await Plotly.relayout(el, { [`${ax}.range`]: range, [`${ax}.autorange`]: false, height: el._fullLayout.height });
    await Plotly.restyle(el, { [key]: zeros }, idx);
  };
  // spring curve: rises past the final height by a few percent, then settles (easeOutBack)
  const ease = (t: number) => { const c1 = 1.5, c3 = c1 + 1; return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2); };
  const grow = async () => {
    if (running || !el.isConnected) return;
    running = true;
    const t0 = performance.now(), dur = 700;
    await new Promise<void>((done) => {
      const frame = () => {
        if (!el.isConnected) return done();
        const t = Math.min(1, (performance.now() - t0) / dur), k = ease(t);
        Promise.resolve(Plotly.restyle(el, { [key]: real.map((a: any[]) => a.map((v) => (v == null ? null : v * k))) }, idx))
          .catch(() => {}).then(() => (t < 1 ? requestAnimationFrame(frame) : done()));
      };
      requestAnimationFrame(frame);
    });
    running = false;
  };
  const replay = async () => { if (!running) { await toZero(); grow(); } };
  toZero().then(() => {
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) { io.disconnect(); grow(); }
    }, { threshold: 0.3 });
    io.observe(el);
    el.__springObserver = io;
  });
  return replay;
}

const headlineOf = (fig?: Figure): Headline | null => ((fig?.layout as any)?.meta?.headline as Headline) ?? null;

/** "<b>Title</b><br><span>subtitle</span>" -> ["Title", "subtitle"] */
function splitTitle(fig: Figure): [string, string] {
  const raw: string = (fig.layout as any)?.title?.text ?? "";
  const [t, ...rest] = raw.split(/<br\s*\/?>/i);
  const strip = (x: string) => x.replace(/<[^>]+>/g, "").trim();
  return [strip(t), strip(rest.join(" "))];
}

export function Chart({ fig, height, onHover, hidden = [] }: { fig: Figure; height?: number; onHover?: (i: number | null) => void; hidden?: string[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const hoverRef = useRef(onHover);
  hoverRef.current = onHover;
  // the y-axis range of the full chart, kept while series are hidden so the rest isn't stretched or squashed
  const frozen = useRef<{ fig: Figure | null; range: number[] | null }>({ fig: null, range: null });
  const sprung = useRef<Figure | null>(null);
  const hiddenKey = hidden.join("|");
  useEffect(() => {
    let alive = true;
    const el = ref.current as any;
    const hl = headlineOf(fig);
    loadPlotly().then((Plotly) => {
      if (!alive || !el) return;
      let data = fig.data as any[];
      const layout: any = { ...fig.layout, autosize: true, ...(height ? { height } : {}) };
      delete layout.width;
      if (hl) {
        // the card header shows the title and the values; the plot keeps only the data
        layout.title = { text: "" };
        layout.margin = { ...(layout.margin || {}), t: hl.keepLegend ? 34 : 14 };
        layout.height = (layout.height || 344) - ((fig.layout as any)?.margin?.t ?? 90) + layout.margin.t;
        layout.showlegend = !!hl.keepLegend;
        layout.hovermode = "x";
        data = data.map((t) => (t.hoverinfo === "skip" ? t : { ...t, hoverinfo: "none", hovertemplate: undefined }));
        if (hidden.length) data = data.map((t) => (hidden.includes(t.name) || hidden.includes(t.legendgroup) ? { ...t, visible: "legendonly" } : t));
        if (frozen.current.fig === fig && frozen.current.range) layout.yaxis = { ...(layout.yaxis || {}), range: frozen.current.range, autorange: false };
      }
      Plotly.react(el, data, layout, { displayModeBar: false, responsive: true });
      if (hl && frozen.current.fig !== fig) {
        const r = el._fullLayout?.yaxis?.range;
        frozen.current = { fig, range: Array.isArray(r) ? [...r] : null };
      }
      if (sprung.current !== fig) {
        sprung.current = fig;
        const replay = springBars(Plotly, el);
        if (replay) { el.removeAllListeners?.("plotly_click"); el.on("plotly_click", replay); }
      }
      if (hl) {
        const base = layout.shapes || [];
        el.removeAllListeners?.("plotly_hover");
        el.removeAllListeners?.("plotly_unhover");
        el.on("plotly_hover", (e: any) => {
          const pt = e?.points?.[0];
          if (!pt) return;
          const i = pt.pointIndex ?? pt.pointNumber ?? 0;
          hoverRef.current?.(i);
          Plotly.relayout(el, { shapes: [...base, { type: "rect", xref: "x", yref: "paper", x0: i - 0.5, x1: i + 0.5, y0: 0, y1: 1,
            fillcolor: "rgba(127,140,150,0.10)", line: { width: 0 }, layer: "below" }] });
        });
        el.on("plotly_unhover", () => { hoverRef.current?.(null); Plotly.relayout(el, { shapes: base }); });
      }
    });
    // resize only a chart that is still on screen and drawn (switching screens mid-draw is fine)
    const ro = new ResizeObserver(() => loadPlotly().then((P) => {
      if (alive && el && el.isConnected && el.offsetParent !== null && (el as any)._fullLayout) {
        Promise.resolve(P.Plots.resize(el)).catch(() => {});
      }
    }));
    if (el) ro.observe(el);
    return () => {
      alive = false;
      ro.disconnect();
      el?.__springObserver?.disconnect?.();
      loadPlotly().then((P) => el && P.purge(el));
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fig, height, hiddenKey]);
  return <div ref={ref} className="chart" />;
}

const shortQ = (label: string) => { const m = label.match(/^FY(\d{2})(\d{2}) (Q\d)$/); return m ? `${m[3]} '${m[2]}` : label; };

/** Title on the left; on the right the values for the hovered quarter (the latest when nothing is hovered). */
function ChartHead({ fig, idx, hidden, toggle }: { fig: Figure; idx: number | null; hidden: string[]; toggle: (name: string) => void }) {
  const hl = headlineOf(fig)!;
  const series = new Set((fig.data as any[]).flatMap((t) => [t.name, t.legendgroup]).filter(Boolean));
  const toggleable = hl.items.filter((it) => series.has(it.name)).map((it) => it.name);
  const [title, sub] = splitTitle(fig);
  const n = hl.x.length;
  const i = idx == null || idx < 0 || idx >= n ? n - 1 : idx;
  return (
    <div className="chart-head">
      <div className="ch-title"><b>{title}</b>{sub && <span>{sub}</span>}</div>
      <div className="ch-vals" aria-live="polite">
        <span className="ch-q">{shortQ(hl.x[i] ?? "")}{idx == null && <em> · latest</em>}</span>
        {hl.items.map((it) => {
          const off = hidden.includes(it.name);
          const body = (<><small>{it.color && <i style={{ background: it.color }} />}{it.name}</small><b>{it.values[i] ?? "n/a"}</b></>);
          // a series can be hidden and shown again; the last visible one can't be hidden
          const canToggle = toggleable.length > 1 && toggleable.includes(it.name);
          return canToggle ? (
            <button key={it.name} className={`ch-item toggle${off ? " off" : ""}`} aria-pressed={!off} onClick={() => toggle(it.name)}
              title={off ? `Show ${it.name}` : `Hide ${it.name}`}>{body}</button>
          ) : <span key={it.name} className="ch-item">{body}</span>;
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- sparkline for KPI cards
export function Sparkline({ values }: { values: number[] }) {
  if (!values || values.length < 2) return null;
  // vertical room above and below the line so the end dot is never clipped by the card edge
  const w = 160, h = 40, pad = 3, padY = 7;
  const min = Math.min(...values), max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => [pad + (i * (w - 2 * pad)) / (values.length - 1), h - padY - ((v - min) / span) * (h - 2 * padY)]);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" ");
  const area = `${line} L${pts[pts.length - 1][0]} ${h} L${pts[0][0]} ${h} Z`;
  const last = pts[pts.length - 1];
  // the line stretches with the card, so the end dot is drawn on top as its own element and stays round
  return (
    <div className="spark-wrap" aria-hidden>
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden>
      <defs>
        <linearGradient id="sg" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="var(--accent)" stopOpacity="0.28" />
          <stop offset="1" stopColor="var(--accent)" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill="url(#sg)" />
      <path d={line} fill="none" stroke="var(--accent)" strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
    <span className="spark-dot" style={{ left: `calc(${(last[0] / w) * 100}% - 3px)`, top: `${(last[1] / h) * 100}%` }} />
    </div>
  );
}

// ---------------------------------------------------------------- "How to read this chart"
export function HowTo({ guideKey, guide, openGuide }: { guideKey: string; guide: Guide | null; openGuide?: (k: string) => void }) {
  const [open, setOpen] = useState(false);
  const g = guide?.charts[guideKey];
  if (!g) return null;
  return (
    <div className="howto">
      <button className="link-btn" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <Icon name="help" size={14} /> How to read this chart <span className={open ? "chev up" : "chev"}>⌄</span>
      </button>
      {open && (
        <div className="howto-body">
          <p><b>What it shows.</b> {g.what}</p>
          <p><b>How to read it.</b> {g.read}</p>
          <p><b>What good looks like.</b> {g.good}</p>
          {g.terms && g.terms.length > 0 && (
            <dl>
              {g.terms.filter((t) => guide?.glossary[t]).map((t) => (
                <div key={t}><dt>{t}</dt><dd>{guide!.glossary[t]}</dd></div>
              ))}
            </dl>
          )}
          {openGuide && <button className="link-btn small" onClick={() => openGuide(guideKey)}>Open in Guide <Icon name="guide" size={13} /></button>}
        </div>
      )}
    </div>
  );
}

export function ChartCard({ fig, guideKey, guide, height, openGuide }: { fig?: Figure; guideKey: string; guide: Guide | null; height?: number; openGuide?: (k: string) => void }) {
  const [idx, setIdx] = useState<number | null>(null);
  const [hidden, setHidden] = useState<string[]>([]);
  useEffect(() => { setHidden([]); }, [fig]);
  if (!fig) return null;
  const hl = headlineOf(fig);
  const toggle = (name: string) => setHidden((h) => {
    if (h.includes(name)) return h.filter((x) => x !== name);
    const series = new Set((fig.data as any[]).flatMap((t) => [t.name, t.legendgroup]).filter(Boolean));
    const plotted = hl!.items.map((it) => it.name).filter((n) => series.has(n));
    return plotted.filter((n) => n !== name && !h.includes(n)).length ? [...h, name] : h;
  });
  return (
    <div className="card chart-card">
      {hl && <ChartHead fig={fig} idx={idx} hidden={hidden} toggle={toggle} />}
      <Chart fig={fig} height={height} onHover={hl ? setIdx : undefined} hidden={hidden} />
      <HowTo guideKey={guideKey} guide={guide} openGuide={openGuide} />
    </div>
  );
}

// ---------------------------------------------------------------- company logo (or monogram)
export function CompanyLogo({ ticker, size = 64 }: { ticker: string; size?: number }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let url: string | null = null;
    setSrc(null);
    setFailed(false);
    logoUrl(ticker).then((u) => {
      url = u;
      if (u) setSrc(u);
      else setFailed(true);
    });
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [ticker]);
  const style = { width: size, height: size, borderRadius: size * 0.28, padding: Math.max(3, Math.round(size * 0.12)) };
  if (src) return <div className="logo-tile" style={style}><img src={src} alt={`${ticker} logo`} /></div>;
  return (
    <div className="logo-tile monogram" style={{ ...style, fontSize: size * 0.36 }}>
      {failed ? ticker.replace(/[^A-Z]/gi, "").slice(0, 2) : ""}
    </div>
  );
}

// ---------------------------------------------------------------- icons (simple line icons)
const PATHS: Record<string, ReactNode> = {
  chevron: <><path d="M6 9l6 6 6-6" /></>,
  analyze: <><path d="M4 19V10M10 19V5M16 19v-7M22 19H2" /></>,
  models: <><rect x="4" y="4" width="16" height="16" rx="3" /><path d="M9 9h6v6H9zM9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2" /></>,
  guide: <><path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z" /><path d="M4 19V5M8 7h7M8 11h7" /></>,
  settings: <><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></>,
  sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
  moon: <><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" /></>,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  download: <><path d="M12 3v12M7 10l5 5 5-5M4 21h16" /></>,
  check: <><path d="m5 12 5 5 9-10" /></>,
  trash: <><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14" /></>,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17.5v.01" /></>,
  external: <><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" /></>,
  file: <><path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z" /><path d="M14 3v5h5" /></>,
  spark: <><path d="M12 3l1.8 5.4L19 10l-5.2 1.6L12 17l-1.8-5.4L5 10l5.2-1.6z" /></>,
  bolt: <><path d="M13 2 4 14h7l-1 8 9-12h-7z" /></>,
  x: <><path d="M6 6l12 12M18 6 6 18" /></>,
  folder: <><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /></>,
  user: <><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3 7 9 6 9-6" /></>,
  star: <><path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" /></>,
  flag: <><path d="M5 21V4" /><path d="M5 4c4-2 7 2 11 0 1.5-.7 3-.7 3-.7v9.4s-1.5 0-3 .7c-4 2-7-2-11 0" /></>,
  bell: <><path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8" /><path d="M10 20a2 2 0 0 0 4 0" /></>,
  refresh: <><path d="M20 11a8 8 0 0 0-14.9-3.9L4 8M4 4v4h4M4 13a8 8 0 0 0 14.9 3.9L20 16M20 20v-4h-4" /></>,
  plus: <><path d="M12 5v14M5 12h14" /></>,
  pulse: <><path d="M2 13h5l2-5 3 9 3-11 2 7h5" /></>,
  compass: <><circle cx="12" cy="12" r="9" /><path d="m15.5 8.5-2 5-5 2 2-5z" /></>,
  book: <><path d="M12 6c-2-1.5-5-2-8-2v14c3 0 6 .5 8 2 2-1.5 5-2 8-2V4c-3 0-6 .5-8 2z" /><path d="M12 6v14" /></>,
};

export function Icon({ name, size = 18 }: { name: keyof typeof PATHS | string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden className="icon">
      {PATHS[name]}
    </svg>
  );
}

export function AppMark({ size = 36 }: { size?: number }) {
  return <img src="/icon.svg" width={size} height={size} alt="" className="app-mark" />;
}

export function fmtBytes(n: number): string {
  if (!n) return "0 MB";
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} GB`;
  return `${Math.round(n / 1e6)} MB`;
}

export function fmtEta(sec: number | null): string {
  if (sec == null || !isFinite(sec)) return "";
  if (sec < 60) return `${Math.max(1, Math.round(sec))}s left`;
  return `${Math.floor(sec / 60)}m ${String(Math.round(sec % 60)).padStart(2, "0")}s left`;
}
