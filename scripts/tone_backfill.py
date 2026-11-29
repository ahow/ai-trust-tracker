"""5-year GDELT native-tone backfill — AI field and per company.

WHAT THIS IS: a long-horizon view of GDELT's OWN article tone (GKG v2.1
V2Tone, computed by GDELT at ingest over the full article text) for AI
coverage and for coverage mentioning each tracked company. It is NOT the
trust score (v0-lexicon direction rescaled 0-100) — it is a separate,
independent series in the INDICATIVE layer. GDELT tone is a word-list
measure with a known negative lean: use relative movement over time and
company-vs-company gaps, never the absolute level (playbook rule).

SOURCE: raw GKG files (data.gdeltproject.org), 96 x 15-min batches/day,
fetched in parallel (8 workers). The file host does not rate-limit like
the DOC API, which hard-429s every IP class tested (2026-11) and is never
called here.

OUTPUT: data/tone_history.jsonl — one line per day:
  {"day", "batches", "field": {"tw","w","n"}, "co": {cid: {"tw","w","n"}}}
  tw = sum(tone*wc), w = sum(wc), n = articles. Daily tone = tw/w is
  DERIVED AT RENDER TIME, so native sums and the full calculation chain
  stay auditable and re-aggregable. Resumable: days already in the file
  are skipped (oldest missing first); --force re-runs a range in place.
  After the loop, docs/sentiment.html is rebuilt via build_sentiment.

Run:
  python3 scripts/tone_backfill.py                     # last 5 years, resume
  python3 scripts/tone_backfill.py --from 2021-11-29 --to 2022-06-30
  python3 scripts/tone_backfill.py --budget-min 330 --force
"""
import sys, os, json, time, datetime
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import requests
import yaml
import collectors, rubric

ROOT = os.path.join(os.path.dirname(__file__), "..")
HISTORY = os.path.join(ROOT, "data", "tone_history.jsonl")
WORKERS = 8            # parallel GKG batch fetches; the file host does not rate-limit
BATCH_TIMEOUT = 90
CHECKPOINT_DAYS = 10   # rewrite the history file every N processed days


def load_companies():
    with open(os.path.join(ROOT, "config", "companies.yaml")) as f:
        return yaml.safe_load(f)["companies"]


def load_history(path=HISTORY):
    """day -> row dict (order-insensitive; write_history re-sorts)."""
    rows = {}
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    r = json.loads(line)
                    rows[r["day"]] = r
    return rows


def write_history(rows, path=HISTORY):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        for day in sorted(rows):
            f.write(json.dumps(rows[day], separators=(",", ":")) + "\n")


def accumulate(recs, companies):
    """Pure aggregation: deduped records -> field + per-company tone sums.

    Company matching is TITLE-ONLY (GKG body text is not available; titles
    carry the signal, and match_companies expects AI context, which the
    upstream GKG relevance filter guarantees). An article mentioning
    several companies counts toward each of them. Untitled records count
    toward the field only.
    """
    field = {"tw": 0.0, "w": 0.0, "n": 0}
    co = {}
    for rec in recs:
        if rec.get("tone") is None:
            continue
        w = rec.get("wc") or 1.0
        field["tw"] += rec["tone"] * w
        field["w"] += w
        field["n"] += 1
        title = rec.get("title") or ""
        if not title:
            continue
        for cid, _where in rubric.match_companies(title, title, companies):
            a = co.setdefault(cid, {"tw": 0.0, "w": 0.0, "n": 0})
            a["tw"] += rec["tone"] * w
            a["w"] += w
            a["n"] += 1
    return {"field": field, "co": co}


def _fetch(url):
    try:
        r = requests.get(url, headers=collectors.UA, timeout=BATCH_TIMEOUT,
                         proxies=collectors._proxies())
        return r.content if r.status_code == 200 else None
    except requests.RequestException:
        return None   # transient network error: batch skipped, day still valid


def fetch_day(day):
    """Download all 96 GKG batches for `day` in parallel; return history row.

    The day window is [day 00:00 UTC, day+1 00:00 UTC), matching
    daily_update's backfill convention (batch T covers [T-15min, T)).
    Missing batches (404s in the archive) are skipped and counted.
    """
    d0 = datetime.date.fromisoformat(day) + datetime.timedelta(days=1)
    end = datetime.datetime(d0.year, d0.month, d0.day, tzinfo=datetime.UTC)
    urls = [collectors.GKG_BASE + ts.strftime("%Y%m%d%H%M%S") + ".gkg.csv.zip"
            for ts in collectors._gkg_batch_times(24, end=end)]
    seen, recs, fetched = set(), [], 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for content in ex.map(_fetch, urls):
            if content is None:
                continue
            fetched += 1
            for rec in collectors._gkg_parse_batch(content):
                if rec["url"] and rec["url"] not in seen:
                    seen.add(rec["url"])
                    recs.append(rec)
    agg = accumulate(recs, load_companies())
    return {"day": day, "batches": fetched, **agg}


def days_between(a, b):
    d0, d1 = datetime.date.fromisoformat(a), datetime.date.fromisoformat(b)
    return [(d0 + datetime.timedelta(days=i)).isoformat()
            for i in range((d1 - d0).days + 1)]


def backfill(from_day=None, to_day=None, budget_min=330, force=False,
             rebuild=True):
    today = datetime.datetime.now(datetime.UTC).date()
    to_day = to_day or (today - datetime.timedelta(days=1)).isoformat()
    from_day = from_day or (today - datetime.timedelta(days=5 * 365)).isoformat()
    rows = load_history()
    todo = [d for d in days_between(from_day, to_day) if force or d not in rows]
    print(f"tone backfill: {from_day}..{to_day} | {len(todo)} days to do "
          f"({'force' if force else 'resume'}; {len(rows)} days on file)")
    t0, done = time.time(), 0
    for d in todo:
        if time.time() - t0 > budget_min * 60:
            print(f"budget exhausted after {done} days — re-run to continue")
            break
        row = fetch_day(d)
        rows[d] = row
        done += 1
        f = row["field"]
        print(f"  {d}  batches={row['batches']:2d}  field n={f['n']:5d} "
              f"tone={(f['tw'] / f['w'] if f['w'] else 0.0):6.2f} "
              f"companies={len(row['co'])}")
        if done % CHECKPOINT_DAYS == 0:   # crash-safe resume point
            write_history(rows)
    write_history(rows)
    print(f"tone backfill pass complete: {done} days in "
          f"{(time.time() - t0) / 60:.0f} min -> {os.path.relpath(HISTORY, ROOT)}")
    if rebuild:
        import build_sentiment
        build_sentiment.build()


if __name__ == "__main__":
    args = sys.argv[1:]
    kw = {}
    if "--from" in args:
        kw["from_day"] = args[args.index("--from") + 1]
    if "--to" in args:
        kw["to_day"] = args[args.index("--to") + 1]
    if "--budget-min" in args:
        kw["budget_min"] = int(args[args.index("--budget-min") + 1])
    if "--force" in args:
        kw["force"] = True
    if "--no-rebuild" in args:
        kw["rebuild"] = False
    backfill(**kw)
