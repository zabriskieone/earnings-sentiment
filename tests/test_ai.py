"""AI summaries, offline: stand-in engines, the number check, caching, and the Claude request shape."""

import json
from types import SimpleNamespace

import pytest

from earnings_sentiment import ai_engines, ai_summary, config, numcheck

FACTS = """Company: NVIDIA CORP (NVDA).
Key numbers:
- Revenue: $96.2B, up 105.9% vs a year earlier.
- Gross margin: 75.0%, up 2.6 pts vs a year earlier.
- Tone index: +0.18, down 0.07 vs a year earlier.
- Health score: 85/100, down 10 pts vs a year earlier.
Red flags: 2 (Earnings manipulation (Beneish), Low earnings quality (accruals))."""


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)


def fake(answer: dict, calls: list | None = None):
    def gen(engine, system, prompt, schema, max_tokens, model):
        if calls is not None:
            calls.append({"engine": engine, "system": system, "prompt": prompt, "schema": schema})
        return json.dumps(answer), {"engine": engine, "label": "test", "seconds": 0.1}
    return gen


def test_numcheck_allows_rounding_and_catches_inventions():
    assert numcheck.unverified("Sales more than doubled to $96 billion, up 106%.", FACTS) == []
    assert numcheck.unverified("It keeps 75 cents of each dollar; health slipped 10 points to 85.", FACTS) == []
    assert numcheck.unverified("Revenue rose 120% to $100B.", FACTS) == ["120%", "$100B"]
    assert numcheck.unverified("In FY2027 Q2 the 10-Q (Item 2.02) showed this.", FACTS) == []  # labels, not figures


def test_brief_drops_points_with_unchecked_numbers_and_keeps_the_rest():
    calls = []
    ans = {"headline": "Sales up 106% to $96.2B, but two accounting checks need a look.",
           "points": [{"text": "Revenue more than doubled to $96.2B.", "signal": "positive", "sources": ["Income statement", "Bogus"]},
                      {"text": "Margins will reach 80% next year.", "signal": "positive", "sources": ["MD&A"]},
                      {"text": "Health slipped 10 points to 85 out of 100.", "signal": "negative", "sources": ["Red flags"]}]}
    out = ai_summary.write("brief", FACTS, "apple", "claude-opus-5-5", "Stable / mixed", gen=fake(ans, calls))
    assert out["headline"].startswith("Sales up 106%") and not out["headline_replaced"]
    assert [p["text"] for p in out["points"]] == ["Revenue more than doubled to $96.2B.", "Health slipped 10 points to 85 out of 100."]
    assert out["points"][0]["sources"] == ["Income statement"]  # unknown source names are dropped
    assert out["removed"] == ["80%"] and out["checked"]
    assert "Use ONLY the facts" in calls[0]["system"] and FACTS in calls[0]["prompt"]


def test_bad_headline_falls_back_to_the_apps_own_verdict():
    ans = {"headline": "Revenue jumped 300%!", "points": []}
    out = ai_summary.write("brief", FACTS, "local", "x", "Sales up 106% in a year, but health slipped 10 points.", gen=fake(ans))
    assert out["headline"] == "Sales up 106% in a year, but health slipped 10 points." and out["headline_replaced"]


def test_results_are_cached_per_facts_engine_and_model():
    calls = []
    ans = {"headline": "Steady quarter.", "points": []}
    ai_summary.write("brief", FACTS, "claude", "claude-opus-5-5", None, gen=fake(ans, calls))
    again = ai_summary.write("brief", FACTS, "claude", "claude-opus-5-5", None, gen=fake(ans, calls))
    assert again["cached"] and len(calls) == 1
    ai_summary.write("brief", FACTS, "claude", "claude-haiku-5-5", None, gen=fake(ans, calls))
    ai_summary.write("brief", FACTS + "\nNew fact.", "claude", "claude-opus-5-5", None, gen=fake(ans, calls))
    ai_summary.write("brief", FACTS, "claude", "claude-opus-5-5", None, force=True, gen=fake(ans, calls))
    assert len(calls) == 4


def test_changes_summary_links_points_to_the_real_sentences():
    ch = {"section": "mdna", "section_name": "MD&A", "new_filing": {"form": "10-Q", "label": "FY2027 Q2"},
          "old_filing": {"label": "FY2026 Q2"}, "counts": {"added": 2, "removed": 1, "reworded": 0},
          "added": [{"text": "Demand continues to exceed supply.", "tags": ["demand"], "tone": 0.6, "notable": True},
                    {"text": "We opened an office.", "tags": [], "tone": 0.0, "notable": False}],
          "removed": [{"text": "Gaming revenue declined.", "tags": ["gaming"], "tone": -0.5, "notable": True}], "reworded": []}
    facts, sentences = ai_summary.changes_facts(ch, "claude")
    assert "1. ADDED [demand]" in facts and len(sentences) == 3
    ans = {"headline": "Supply, not demand, is now the limit.", "points": [
        {"title": "Supply is the limit", "text": "Management now says demand is bigger than what it can make.", "signal": "positive", "sentence_ids": [1, 99]}]}
    out = ai_summary.write("changes", facts, "claude", "claude-opus-5-5", None, sentences, gen=fake(ans))
    assert out["points"][0]["sentences"] == [sentences[1]]  # unknown ids are ignored; the quotes are the filing's own


def test_week_summary_keeps_the_sentences_that_check_out():
    out = ai_summary.write("week", FACTS, "apple", "x", "Fallback.",
                           gen=fake({"summary": "NVIDIA's health is 85. Sales rose 250%. Two red flags remain."}))
    assert out["summary"] == "NVIDIA's health is 85. Two red flags remain."
    assert out["removed"] == ["250%"] and out["summary_replaced"] is False


def test_week_summary_falls_back_to_the_apps_own_words_when_nothing_checks_out():
    out = ai_summary.write("week", FACTS, "apple", "x", "Two of your four companies are improving.",
                           gen=fake({"summary": "Sales rose 250%."}))
    assert out["summary"] == "Two of your four companies are improving." and out["summary_replaced"] is True


def test_week_summary_accepts_a_plain_paragraph():
    def gen(*a):
        return "NVIDIA's health is 85 out of 100 and it has two red flags to watch.", {"engine": "apple", "label": "t"}
    assert ai_summary.write("week", FACTS, "apple", "x", gen=gen)["summary"].startswith("NVIDIA's health is 85")


def test_on_device_engines_get_a_second_try_at_valid_json():
    answers = iter(["Sorry, here you go:", json.dumps({"headline": "Revenue up 105.9%", "points": []})])
    calls = []

    def gen(*a):
        calls.append(1)
        return next(answers), {"engine": "apple", "label": "t"}
    assert ai_summary.write("brief", FACTS, "apple", "x", gen=gen)["headline"] == "Revenue up 105.9%"
    assert len(calls) == 2


def test_apple_waits_and_retries_when_busy(monkeypatch):
    monkeypatch.setattr(ai_engines, "apple_status", lambda force=False: {"available": True, "reason": None})
    replies = iter([("", "rateLimited(Context)"), ("", "concurrentRequests(Context)"), ('{"summary": "ok"}', "")])
    seen = []
    monkeypatch.setattr(ai_engines, "_apple_once", lambda req: (seen.append(json.loads(req)), next(replies))[1])
    assert ai_engines.apple_generate("s", "p", 100, {"type": "object"}, waits=(0, 0)) == '{"summary": "ok"}'
    assert len(seen) == 3 and seen[0]["schema"] == {"type": "object"}


def test_apple_busy_after_retries_is_a_friendly_error(monkeypatch):
    monkeypatch.setattr(ai_engines, "apple_status", lambda force=False: {"available": True, "reason": None})
    monkeypatch.setattr(ai_engines, "_apple_once", lambda req: ("", "rateLimited(Context)"))
    with pytest.raises(ai_engines.AIError, match="busy"):
        ai_engines.apple_generate("s", "p", 100, waits=(0,))


def test_week_facts_are_shorter_for_apple():
    today = {"date": "2026-12-09", "headline": "H", "lede": "L", "companies": [],
             "soon": [{"name": f"C{i}", "date": "2027-01-2{i}"} for i in range(5)],
             "news": [{"name": f"N{i}", "date": "2026-12-01", "title": "t"} for i in range(6)]}
    assert ai_summary.week_facts(today, "apple").count("\n- ") == 6
    assert ai_summary.week_facts(today, "local").count("\n- ") == 11


def test_unparseable_answer_is_a_friendly_error():
    def gen(*a):
        return "Sorry, I can't.", {}
    with pytest.raises(ai_engines.AIError, match="expected form"):
        ai_summary.write("brief", FACTS, "apple", "x", gen=gen)


class FakeClaude:
    def __init__(self, stop="end_turn"):
        self.calls, self.stop = [], stop
        self.messages = SimpleNamespace(create=self._create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason=self.stop, model=kw["model"],
                               content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text='{"summary": "ok"}')],
                               usage=SimpleNamespace(input_tokens=12000, output_tokens=600))


def test_claude_request_uses_structured_output_and_fallback():
    c = FakeClaude()
    text, meta = ai_engines.claude_generate("sys", "prompt", {"type": "object"}, 8000, "claude-opus-5-5", key="k", client=c)
    kw = c.calls[0]
    assert text == '{"summary": "ok"}' and kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"] and "temperature" not in kw
    assert meta["cost"] == pytest.approx(12000 * 4 / 1e6 + 600 * 20 / 1e6)
    ai_engines.claude_generate("sys", "p", {}, 8000, "claude-haiku-5-5", key="k", client=c)
    assert "fallbacks" not in c.calls[1]  # Haiku has no server-side fallback
    with pytest.raises(ai_engines.AIError, match="declined"):
        ai_engines.claude_generate("sys", "p", {}, 8000, "claude-opus-5-5", key="k", client=FakeClaude("refusal"))


def test_engines_report_why_they_are_unavailable_here():
    assert ai_engines.apple_status(force=True)["available"] is False
    st = ai_engines.local_status()
    assert st["installed"] is False and st["size"] == 2491874272
    assert not ai_engines.valid_claude_key("abc") and ai_engines.valid_claude_key("sk-ant-api03-" + "x" * 40)


def test_dates_must_be_ones_the_facts_mention():
    src = "Results 8-K filed 2026-11-17. Expected next results 2027-02-24."
    assert numcheck.unverified("Results came out on 17 November; next ones around Feb 24, 2027.", src) == []
    assert numcheck.unverified("It reports again on 3 March.", src) == ["03-03"]


def test_placeholder_ellipses_are_stripped_and_long_week_summaries_trimmed():
    assert ai_summary._tidy("... Apple is doing well. …") == "Apple is doing well."
    assert ai_summary._tidy("“Sales rose.”") == "Sales rose."
    long = " ".join(f"Sentence number {i} is here." for i in range(40))
    short = ai_summary._shorten(long)
    assert len(short.split()) <= ai_summary.WEEK_WORDS and short.endswith(".")
    assert ai_summary._shorten("One very long first sentence " * 30) .startswith("One")


def test_secrets_are_private_from_the_start_and_a_damaged_file_is_kept(tmp_path, monkeypatch):
    import os
    import stat

    from earnings_sentiment import secretstore
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    secretstore.save("anthropic_key", "sk-ant-1")
    p = tmp_path / "secrets.json"
    if os.name == "posix":
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
    p.write_text("{not json")
    assert secretstore.load() == {}
    secretstore.save("alpha_vantage_key", "AV1")
    assert secretstore.load() == {"alpha_vantage_key": "AV1"}
    assert [f.read_text() for f in tmp_path.glob("secrets.damaged-*.bak")] == ["{not json"]


def test_numcheck_checks_direction_units_and_words():
    facts = "Revenue: $96.2B, up 105.9% vs a year earlier.\nTone index: +0.18, down 0.07 vs a year earlier.\nF-Score: 7/9."
    assert numcheck.unverified("Revenue grew 105.9%.", facts) == []
    assert numcheck.unverified("Revenue fell 105.9%.", facts) == ["105.9%"]        # wrong direction
    assert numcheck.unverified("Tone slipped 0.07.", facts) == []
    assert numcheck.unverified("Tone rose 0.07.", facts) == ["0.07"]
    assert numcheck.unverified("Revenue was 96.2%.", facts) == ["96.2%"]          # money written as a percent
    assert numcheck.unverified("An F-Score of seven points.", facts) == []          # spelled-out number
    assert numcheck.unverified("An F-Score of eight points.", facts) == ["8 points"]
    assert numcheck.unverified("Sales doubled.", facts) == []                       # about +100%: matches 105.9%
    assert numcheck.unverified("Sales halved.", facts) == ["halved"]
    assert numcheck.unverified("Revenue fell to -$10.9B.", "Net cash: -$10.9B, down from $48.3B") == []  # a level
