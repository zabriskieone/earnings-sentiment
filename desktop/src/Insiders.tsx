import { useState } from "react";
import { openExternal, type InsiderData, type InsiderTrade } from "./api";
import { Icon } from "./components";

// Insiders tab: open-market purchases first (they carry the signal), sales de-emphasised.

export const money = (v: number | null | undefined) => {
  if (v == null) return "–";
  const a = Math.abs(v);
  const s = a >= 1e9 ? `$${(a / 1e9).toFixed(2)}B` : a >= 1e6 ? `$${(a / 1e6).toFixed(1)}M` : a >= 1e3 ? `$${(a / 1e3).toFixed(0)}K` : `$${a.toFixed(0)}`;
  return v < 0 ? "−" + s : s;
};
const num = (v: number | null | undefined) => (v == null ? "–" : Math.round(v).toLocaleString("en-US"));

function TradeRows({ trades }: { trades: InsiderTrade[] }) {
  return (
    <table className="table ins-table">
      <thead><tr><th>Date</th><th>Who</th><th className="num">Shares</th><th className="num">Price</th><th className="num">Value</th><th className="num">Owns after</th><th aria-label="Filing" /></tr></thead>
      <tbody>{trades.map((t, i) => (
        <tr key={i}>
          <td>{t.date}</td>
          <td><b>{t.owner}</b><div className="muted tiny">{t.role}{t.direct ? "" : " · indirect (trust or family)"}</div></td>
          <td className="num">{num(t.shares)}</td>
          <td className="num">{t.price == null ? "–" : `$${t.price.toFixed(2)}`}</td>
          <td className="num"><b>{money(t.value)}</b>{t.planned && <div><span className="pill tiny-pill" title="Made under a pre-arranged Rule 10b5-1 trading plan">planned</span></div>}</td>
          <td className="num muted">{num(t.owned_after)}</td>
          <td><button className="icon-btn" onClick={() => openExternal(t.url)} aria-label={`Open the Form 4 filed ${t.filed}`} title="Open the Form 4"><Icon name="external" size={14} /></button></td>
        </tr>
      ))}</tbody>
    </table>
  );
}

export default function InsidersTab({ data, openGuide }: { data: InsiderData | null | undefined; openGuide: (k: string) => void }) {
  const [showSales, setShowSales] = useState(false);
  const help = <button className="link-btn small" onClick={() => openGuide("insiders")}><Icon name="help" size={14} /> How to read this</button>;
  if (!data) {
    return <div className="card"><div className="card-head"><h3>Insider trades</h3>{help}</div>
      <p className="muted">Insider trades could not be read for this analysis. Run it again to retry.</p></div>;
  }
  const s = data.summary;
  const buys = data.trades.filter((t) => t.kind === "buy");
  const sells = data.trades.filter((t) => t.kind === "sell");
  const plannedPct = s.sells.value ? Math.round((s.sells.planned_value / s.sells.value) * 100) : 0;
  const routine = Object.entries(data.routine);
  return (
    <>
      <div className="grid three ins-cards">
        <div className={`card ins-card ins-buy ${s.buys.count ? "has" : ""}`}>
          <span className="muted small">Bought on the open market</span>
          <b className="big">{money(s.buys.value)}</b>
          <span className="small">{s.buys.count ? `${s.buys.count} purchase${s.buys.count > 1 ? "s" : ""} by ${s.buys.people.length} insider${s.buys.people.length > 1 ? "s" : ""}` : "No purchases"}
            {s.cluster_buying && <span className="pill up" style={{ marginLeft: 6 }}>cluster buying</span>}</span>
        </div>
        <div className="card ins-card">
          <span className="muted small">Sold</span>
          <b className="big muted-big">{money(s.sells.value)}</b>
          <span className="small muted">{s.sells.count ? `${s.sells.count} sale${s.sells.count > 1 ? "s" : ""} by ${s.sells.people.length} insider${s.sells.people.length > 1 ? "s" : ""}${plannedPct ? ` · ${plannedPct}% planned (10b5-1)` : ""}` : "No sales"}</span>
        </div>
        <div className="card ins-card">
          <span className="muted small">Routine activity (not shown as trades)</span>
          <span className="small">{routine.length ? routine.slice(0, 4).map(([k, v]) => `${v} ${k}`).join(" · ") : "None"}</span>
          <span className="muted tiny">From {data.filings} Form 4 filings since {data.since}{data.truncated ? " (most recent 200 read)" : ""}.</span>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><h3>Purchases · last 12 months</h3>{help}</div>
        {buys.length ? <TradeRows trades={buys} />
          : <p className="muted">No director, officer or 10% owner bought shares on the open market in the last 12 months. That is common at large
            companies, where insiders are paid in shares and rarely need to buy.</p>}
      </div>

      {sells.length > 0 && (
        <div className="card">
          <div className="card-head"><h3>Sales · last 12 months</h3>
            <button className="btn ghost small" onClick={() => setShowSales(!showSales)} aria-expanded={showSales}>{showSales ? "Hide" : `Show ${sells.length}`} sales</button></div>
          <p className="muted small">Insiders sell for many reasons (taxes, diversification, a house), so research finds sales say much less than purchases.
            Planned sales were arranged in advance under a 10b5-1 plan.</p>
          {showSales && <TradeRows trades={sells} />}
        </div>
      )}

      {s.people.length > 0 && (
        <div className="card">
          <h3>By person</h3>
          <table className="table"><thead><tr><th>Insider</th><th>Role</th><th className="num">Bought</th><th className="num">Sold</th><th className="num">Trades</th><th>Last</th></tr></thead>
            <tbody>{s.people.map((p) => (
              <tr key={p.owner}><td><b>{p.owner}</b></td><td className="muted small">{p.role}</td>
                <td className={`num ${p.bought ? "up" : "muted"}`}>{p.bought ? money(p.bought) : "–"}</td>
                <td className="num muted">{p.sold ? money(p.sold) : "–"}</td><td className="num">{p.trades}</td><td className="muted small">{p.last}</td></tr>
            ))}</tbody></table>
        </div>
      )}
      <p className="muted small">Source: SEC Form 4 filings (filed within two business days of each trade). Only open-market or private purchases
        (code P) and sales (code S) of the company's shares count as trades here.</p>
    </>
  );
}
