"""Form 4 parsing (offline, from a trimmed real-world layout)."""

import pytest

from earnings_sentiment import insiders

FORM4 = """<?xml version="1.0"?>
<ownershipDocument>
  <documentType>4</documentType>
  <reportingOwner>
    <reportingOwnerId><rptOwnerCik>1</rptOwnerCik><rptOwnerName>DOE JANE Q</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><isDirector>1</isDirector><isOfficer>1</isOfficer><officerTitle>CEO</officerTitle></reportingOwnerRelationship>
  </reportingOwner>
  <aff10b5One>{planned}</aff10b5One>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <securityTitle><value>Common Stock</value></securityTitle>
      <transactionDate><value>2026-11-02</value></transactionDate>
      <transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>1000</value></transactionShares>
        <transactionPricePerShare><value>50.5</value></transactionPricePerShare>
      </transactionAmounts>
      <postTransactionAmounts><sharesOwnedFollowingTransaction><value>9000</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
      <ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-11-02</value></transactionDate>
      <transactionCoding><transactionCode>F</transactionCode></transactionCoding>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
  <derivativeTable>
    <derivativeTransaction><transactionCoding><transactionCode>M</transactionCode></transactionCoding></derivativeTransaction>
  </derivativeTable>
</ownershipDocument>"""


def test_purchase_is_a_trade_and_routine_codes_are_counted():
    d = insiders.parse_form4(FORM4.format(code="P", planned="false"))
    assert d["owner"] == "Doe Jane Q" and d["role"] == "CEO, Director"
    (t,) = d["trades"]
    assert t["kind"] == "buy" and t["shares"] == 1000 and t["value"] == pytest.approx(50500) and not t["planned"]
    assert d["routine"] == {"F": 1, "M": 1}


def test_planned_sale_is_marked():
    d = insiders.parse_form4(FORM4.format(code="S", planned="true"))
    assert d["trades"][0]["kind"] == "sell" and d["trades"][0]["planned"]


def test_refuses_entity_declarations():
    with pytest.raises(ValueError):
        insiders.parse_form4('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><ownershipDocument/>')


def test_summary_highlights_buyers():
    trades = [
        {"kind": "buy", "owner": o, "role": "Director", "date": "2026-10-0" + str(i), "shares": 10, "value": 1000.0}
        for i, o in enumerate(["A", "B", "C"], 1)
    ] + [{"kind": "sell", "owner": "D", "role": "CFO", "date": "2026-09-01", "shares": 5, "value": 400.0, "planned": True}]
    trades.sort(key=lambda t: t["date"], reverse=True)
    s = insiders.summarise(trades)
    assert s["buys"]["count"] == 3 and s["cluster_buying"] and s["net_value"] == pytest.approx(2600)
    assert s["sells"]["planned_value"] == 400 and s["last_buy"]["owner"] == "C"
    assert s["people"][0]["bought"] > 0


def test_raw_xml_url_strips_the_xsl_folder():
    from datetime import date

    from earnings_sentiment.edgar import Filing
    f = Filing("4", "0001140361-26-046868", date(2026, 12, 2), None, "xslF345X06/form4.xml", "", "0000320193")
    assert insiders.raw_xml_url(f).endswith("/000114036126046868/form4.xml")
