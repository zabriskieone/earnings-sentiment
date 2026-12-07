import { useState } from "react";
import type { RedFlags as RF, RedFlagCheck } from "./api";
import { Icon } from "./components";

// Health tab: Beneish M-Score, Altman Z'' and accruals, with what drives each one.

const fmt = (v: number | null | undefined, d = 2, signed = false) =>
  v == null ? "n/a" : (signed && v > 0 ? "+" : "") + v.toFixed(d);

function Status({ c, kind }: { c: RedFlagCheck | null | undefined; kind: "beneish" | "altman" | "accruals" }) {
  if (!c || !c.available) return <span className="pill">n/a</span>;
  if (kind === "altman") {
    const z = c.zone;
    return <span className={`pill ${z === "safe" ? "up" : z === "distress" ? "down" : "warn"}`}>{z === "safe" ? "Safe zone" : z === "distress" ? "Distress zone" : "Grey zone"}</span>;
  }
  return <span className={`pill ${c.flag ? "down" : "up"}`}>{c.flag ? "Flagged" : "Clear"}</span>;
}

/** A horizontal scale with the cut-off(s) marked and the company's value as a dot. */
function Scale({ value, min, max, marks, goodHigh }: { value: number; min: number; max: number; marks: { at: number; label: string }[]; goodHigh: boolean }) {
  const pos = (v: number) => `${Math.min(100, Math.max(0, ((v - min) / (max - min)) * 100))}%`;
  return (
    <div className={`rf-scale ${goodHigh ? "good-high" : "good-low"}`} aria-hidden="true">
      <div className="rf-track" />
      {marks.map((m) => <span key={m.label} className="rf-mark" style={{ left: pos(m.at) }}><i />{m.label}</span>)}
      <span className="rf-dot" style={{ left: pos(value) }} />
    </div>
  );
}

function Drivers({ c }: { c: RedFlagCheck }) {
  const [open, setOpen] = useState(false);
  if (!c.components?.length) return null;
  return (
    <>
      <button className="link-btn small rf-more" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? "Hide" : "Show"} what drives it</button>
      {open && (
        <table className="table rf-table"><tbody>
          {c.components.map((p) => (
            <tr key={p.key} className={p.warning ? "warn-row" : ""}>
              <td><b>{p.key}</b> <span className="muted small">{p.name}</span>
                <div className="muted tiny">{p.meaning}{p.assumed ? " · missing in SEC data, counted as neutral" : ""}</div></td>
              <td className="num">{p.assumed ? "–" : p.value.toFixed(2)}</td>
              <td className="num muted">{p.contribution > 0 ? "+" : ""}{p.contribution.toFixed(2)}</td>
            </tr>
          ))}
        </tbody></table>
      )}
    </>
  );
}

export default function RedFlagsCard({ rf, quarter, openGuide }: { rf: RF | null | undefined; quarter: string; openGuide: (k: string) => void }) {
  if (!rf) return null;
  const help = <button className="link-btn small" onClick={() => openGuide("redflags")}><Icon name="help" size={14} /> How to read this</button>;
  if (!rf.applicable) {
    return (
      <div className="card rf">
        <div className="card-head"><h3>Red flags · {quarter}</h3>{help}</div>
        <p className="muted">{rf.reason}</p>
      </div>
    );
  }
  const b = rf.beneish, z = rf.altman, a = rf.accruals;
  const hist = rf.history ?? [];
  const trail = (k: "beneish" | "altman" | "accruals", d: number, pct = false) =>
    hist.filter((h) => h[k] != null).slice(-4).map((h) => `${h.quarter.replace(/^FY\d{2}(\d{2}) /, "'$1 ")} ${pct ? fmt((h[k] as number) * 100, 0, true) + "%" : fmt(h[k], d, k === "beneish")}`).join("  ·  ");
  return (
    <div className="card rf">
      <div className="card-head">
        <h3>Red flags · {quarter}</h3>
        <span className={`pill ${rf.count ? "down" : "up"}`}>{rf.count ? `${rf.count} flagged` : "None flagged"}</span>
        {help}
      </div>
      <p className="muted small">Three published screens computed from the company's SEC data (latest four quarters vs the four before).
        A flag is a reason to read the filing closely, not proof of a problem.</p>
      <div className="rf-grid">
        <section>
          <header><b>Earnings manipulation</b><span className="muted small">Beneish M-Score</span><Status c={b} kind="beneish" /></header>
          {b?.available ? (<>
            <div className="rf-value">{fmt(b.score, 2, true)}</div>
            <Scale value={b.score!} min={-4} max={0} marks={[{ at: -1.78, label: "−1.78" }]} goodHigh={false} />
            <p className="small">{b.summary}.</p>
            {b.flag && <p className="muted tiny">Fast-growing companies can score high on growth alone; check which items drive it.</p>}
            <Drivers c={b} />
          </>) : <p className="muted small">{b?.reason}</p>}
          {trail("beneish", 2) && <p className="muted tiny rf-trail">{trail("beneish", 2)}</p>}
        </section>
        <section>
          <header><b>Financial distress</b><span className="muted small">Altman Z″-Score</span><Status c={z} kind="altman" /></header>
          {z?.available ? (<>
            <div className="rf-value">{fmt(z.score)}</div>
            <Scale value={z.score!} min={-2} max={8} marks={[{ at: 1.1, label: "1.1" }, { at: 2.6, label: "2.6" }]} goodHigh />
            <p className="small">{z.summary}.</p>
            {z.retained_earnings_missing && <p className="muted tiny">Retained earnings aren't tagged in the SEC data, so that part counts as zero.</p>}
            <Drivers c={z} />
          </>) : <p className="muted small">{z?.reason}</p>}
          {trail("altman", 2) && <p className="muted tiny rf-trail">{trail("altman", 2)}</p>}
        </section>
        <section>
          <header><b>Earnings quality</b><span className="muted small">Accruals (Sloan)</span><Status c={a} kind="accruals" /></header>
          {a?.available ? (<>
            <div className="rf-value">{fmt(a.score! * 100, 1, true)}%</div>
            <Scale value={a.score! * 100} min={-20} max={30} marks={[{ at: 0, label: "0" }, { at: 10, label: "10%" }]} goodHigh={false} />
            <p className="small">{a.summary}.</p>
            <p className="muted tiny">(Net income − operating cash flow) ÷ average assets, trailing 12 months.</p>
          </>) : <p className="muted small">{a?.reason}</p>}
          {trail("accruals", 1, true) && <p className="muted tiny rf-trail">{trail("accruals", 1, true)}</p>}
        </section>
      </div>
    </div>
  );
}
