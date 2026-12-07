"""Insider trades: what directors, officers and 10% owners bought and sold (SEC Form 4).

Form 4 must be filed within two business days of a trade (SEC Investor Bulletin, Forms 3, 4, 5).
Only open-market or private purchases (code P) and sales (code S) of the company's
shares are shown as trades. Grants, option exercises, tax withholding and gifts (codes
A, M, F, G and others) are routine pay and estate planning, so they are only counted.

Research: Lakonishok, J. & Lee, I. (2001). Are Insider Trades Informative? Review of
Financial Studies 14(1), 79-111. doi:10.1093/rfs/14.1.79. Insider purchases predicted
returns; sales showed no clear predictive power. So purchases are highlighted here and
sales de-emphasised. Sales made under a pre-arranged Rule 10b5-1 plan (flagged on the form
since April 2023) say even less, and are marked "planned".
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date, timedelta
from typing import Callable

from .edgar import EdgarClient, Filing, _parse_filings

WINDOW_DAYS = 365
MAX_FILINGS = 200          # very busy filers: read the most recent 200 forms
ROUTINE = {"A": "grants and awards", "M": "option exercises", "F": "shares withheld for tax",
           "G": "gifts", "C": "conversions", "D": "returned to the company", "J": "other"}


def _t(el, path: str) -> str:
    x = el.find(path)
    return (x.text or "").strip() if x is not None and x.text else ""


def _num(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except (TypeError, ValueError, AttributeError):
        return None


def raw_xml_url(f: Filing) -> str:
    """The primary document is an XSL-rendered view (xslF345X06/form4.xml); the raw XML has the same name one level up."""
    return f"{f.folder_url}/{f.primary_document.split('/')[-1]}"


def parse_form4(xml: str, url: str = "") -> dict:
    """{owner, role, planned, trades: [...], routine: {code: count}} from one Form 4 XML document."""
    if "<!ENTITY" in xml or "<!DOCTYPE" in xml:  # never expand entities from a downloaded file
        raise ValueError("unexpected XML declarations")
    root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    owners = root.findall("reportingOwner")
    names = [_t(o, "reportingOwnerId/rptOwnerName") for o in owners]
    rel = owners[0].find("reportingOwnerRelationship") if owners else None
    roles = []
    if rel is not None:
        if _t(rel, "isOfficer") in ("1", "true"):
            roles.append(_t(rel, "officerTitle") or "Officer")
        if _t(rel, "isDirector") in ("1", "true"):
            roles.append("Director")
        if _t(rel, "isTenPercentOwner") in ("1", "true"):
            roles.append("10% owner")
        if not roles and _t(rel, "isOther") in ("1", "true"):
            roles.append(_t(rel, "otherText") or "Other")
    planned_form = _t(root, "aff10b5One") in ("1", "true")
    footnotes = " ".join((f.text or "") for f in root.iter("footnote")).lower()
    planned = planned_form or "10b5-1" in footnotes
    trades, routine = [], defaultdict(int)
    for tx in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = _t(tx, "transactionCoding/transactionCode")
        if code not in ("P", "S"):
            routine[code or "?"] += 1
            continue
        shares = _num(_t(tx, "transactionAmounts/transactionShares/value"))
        price = _num(_t(tx, "transactionAmounts/transactionPricePerShare/value"))
        trades.append({
            "date": _t(tx, "transactionDate/value")[:10], "code": code, "kind": "buy" if code == "P" else "sell",
            "shares": shares, "price": price, "value": shares * price if shares and price else None,
            "owned_after": _num(_t(tx, "postTransactionAmounts/sharesOwnedFollowingTransaction/value")),
            "direct": _t(tx, "ownershipNature/directOrIndirectOwnership/value") != "I",
            "security": _t(tx, "securityTitle/value"), "planned": planned and code == "S",
        })
    for tx in root.findall("derivativeTable/derivativeTransaction"):
        routine[_t(tx, "transactionCoding/transactionCode") or "?"] += 1
    names = [n.title() if n.isupper() else n for n in names]  # SEC often stores "LAST FIRST M" in capitals
    owner = names[0] if names else "Unknown"
    if len(names) > 1:
        owner += f" and {len(names) - 1} other{'s' if len(names) > 2 else ''}"
    roles = [r.title() if r.isupper() and r != "CEO" else r for r in roles]
    return {"owner": owner, "role": ", ".join(roles) or "Insider", "planned": planned, "trades": trades,
            "routine": dict(routine), "url": url}


def insider_activity(client: EdgarClient, cik: str, days: int = WINDOW_DAYS,
                     progress: Callable[[int, int], None] | None = None, today: date | None = None) -> dict:
    sub = client.submissions(cik)
    since = (today or date.today()) - timedelta(days=days)
    forms = [f for f in _parse_filings(sub["filings"]["recent"], cik, ("4",)) if f.filing_date >= since]
    forms.sort(key=lambda f: f.filing_date, reverse=True)
    truncated = len(forms) > MAX_FILINGS
    forms = forms[:MAX_FILINGS]
    trades, routine, errors = [], defaultdict(int), 0
    for i, f in enumerate(forms):
        if progress:
            progress(i, len(forms))
        try:
            doc = parse_form4(client.get(raw_xml_url(f), ttl_hours=None), f.document_url)
        except Exception:
            errors += 1
            continue
        for k, v in doc["routine"].items():
            routine[k] += v
        for t in doc["trades"]:
            if t["date"] and t["date"] >= since.isoformat():
                trades.append(t | {"owner": doc["owner"], "role": doc["role"], "url": doc["url"], "filed": f.filing_date.isoformat()})
    trades.sort(key=lambda t: t["date"], reverse=True)
    return {"days": days, "since": since.isoformat(), "filings": len(forms), "truncated": truncated, "errors": errors,
            "trades": trades, "routine": {ROUTINE.get(k, f"code {k}"): v for k, v in sorted(routine.items(), key=lambda x: -x[1])},
            "summary": summarise(trades)}


def summarise(trades: list[dict]) -> dict:
    def side(kind: str) -> dict:
        ts = [t for t in trades if t["kind"] == kind]
        people = sorted({t["owner"] for t in ts})
        return {"count": len(ts), "people": people, "shares": sum(t["shares"] or 0 for t in ts),
                "value": sum(t["value"] or 0 for t in ts),
                "planned_value": sum(t["value"] or 0 for t in ts if t.get("planned"))}
    buys, sells = side("buy"), side("sell")
    by_person: dict[str, dict] = {}
    for t in trades:
        p = by_person.setdefault(t["owner"], {"owner": t["owner"], "role": t["role"], "bought": 0.0, "sold": 0.0, "trades": 0, "last": t["date"]})
        p["bought" if t["kind"] == "buy" else "sold"] += t["value"] or 0
        p["trades"] += 1
    return {"buys": buys, "sells": sells, "net_value": buys["value"] - sells["value"],
            "cluster_buying": len(buys["people"]) >= 3,
            "last_buy": next((t for t in trades if t["kind"] == "buy"), None),
            "people": sorted(by_person.values(), key=lambda p: -(p["bought"] * 10 + p["sold"]))}
