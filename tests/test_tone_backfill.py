"""Tests for the 5-year GDELT native-tone backfill and view builder.
Network-free: fetch_day is not exercised here (GKG host integration is
covered by the Actions workflow logs, not unit tests).
"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import tone_backfill as tb
import build_sentiment as bs

COMPANIES = [
    {"id": "openai", "name": "OpenAI", "aliases_ci": ["openai", "chatgpt"],
     "aliases_cs": []},
    {"id": "anthropic", "name": "Anthropic", "aliases_ci": ["anthropic", "claude"],
     "aliases_cs": []},
]


def rec(url, tone, wc, title=""):
    return {"url": url, "domain": "x.com", "title": title, "tone": tone,
            "wc": wc, "published_utc": None, "gkg_date": "20240101000000"}


def test_accumulate_wordcount_weighted():
    out = tb.accumulate([rec("a", 2.0, 100), rec("b", -4.0, 300)], COMPANIES)
    f = out["field"]
    assert f["n"] == 2
    assert f["tw"] == 2.0 * 100 - 4.0 * 300
    assert f["w"] == 400
    # derived tone must be the wc-weighted mean
    assert abs(f["tw"] / f["w"] - (-1000 / 400)) < 1e-9


def test_accumulate_title_match_and_multi_company():
    recs = [rec("a", 1.0, 10, title="OpenAI and Anthropic disagree on safety")]
    out = tb.accumulate(recs, COMPANIES)
    assert set(out["co"]) == {"openai", "anthropic"}   # one article, two companies
    assert out["co"]["openai"]["n"] == 1


def test_accumulate_untitled_counts_field_only():
    out = tb.accumulate([rec("a", 3.0, 50, title="")], COMPANIES)
    assert out["field"]["n"] == 1
    assert out["co"] == {}


def test_accumulate_none_tone_skipped():
    r = rec("a", None, 50, title="OpenAI news")
    out = tb.accumulate([r], COMPANIES)
    assert out["field"]["n"] == 0
    assert out["co"] == {}


def test_history_roundtrip_and_resort(tmp_path):
    p = tmp_path / "h.jsonl"
    rows = {"2024-01-02": {"day": "2024-01-02", "batches": 96,
                           "field": {"tw": 1, "w": 2, "n": 3}, "co": {}},
            "2024-01-01": {"day": "2024-01-01", "batches": 95,
                           "field": {"tw": 0, "w": 1, "n": 1}, "co": {}}}
    tb.write_history(rows, path=str(p))
    loaded = tb.load_history(path=str(p))
    assert loaded == rows
    # file written oldest-first
    days = [json.loads(l)["day"] for l in p.read_text().splitlines()]
    assert days == ["2024-01-01", "2024-01-02"]


def test_days_between():
    assert tb.days_between("2024-01-30", "2024-02-01") == \
        ["2024-01-30", "2024-01-31", "2024-02-01"]


def test_summarise_derives_tone_share_and_skips_empty():
    rows = {
        "2024-01-01": {"day": "2024-01-01", "batches": 96,
                       "field": {"tw": -10.0, "w": 20.0, "n": 4},
                       "co": {"openai": {"tw": 3.0, "w": 6.0, "n": 2}}},
        "2024-01-02": {"day": "2024-01-02", "batches": 96,
                       "field": {"tw": 0.0, "w": 0.0, "n": 0}, "co": {}},
    }
    field, co = bs.summarise(rows)
    assert field == [["2024-01-01", -0.5, 4]]           # empty day omitted
    assert co["openai"] == [["2024-01-01", 0.5, 2, 50.0]]  # share = 2/4 = 50%


def test_build_sentiment_smoke(tmp_path):
    hist = tmp_path / "h.jsonl"
    row = {"day": "2024-01-01", "batches": 96,
           "field": {"tw": -10.0, "w": 20.0, "n": 4},
           "co": {"openai": {"tw": 3.0, "w": 6.0, "n": 2}}}
    hist.write_text(json.dumps(row) + "\n")
    out = tmp_path / "sentiment.html"
    bs.build(history=str(hist), out=str(out))
    html = out.read_text()
    assert "window.__DATA__" in html
    assert '"openai"' in html and "AI-field baseline" in html


def test_build_sentiment_empty_history(tmp_path):
    out = tmp_path / "s.html"
    bs.build(history=str(tmp_path / "missing.jsonl"), out=str(out))
    assert "No tone history yet" in out.read_text()
