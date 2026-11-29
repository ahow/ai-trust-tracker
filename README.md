# AI Trust Tracker

Tracks trust in AI — the field as a whole and individual companies — from free
news and social sources only. No paid APIs.

**Throughline:** surveys anchor the *Public* lens level; discourse supplies daily
movement in every lens. Media, Business and Technical lenses are **discourse
indices** (provisional) until per-lens anchors exist. Sources within a lens are
blended by inverse variance with a 40% cap; lenses combine by stated weights.
Every series is stored separately; the composite is one view, never the only one.

## Sources (all free)

| Source | Lens | Access | Notes |
| --- | --- | --- | --- |
| GDELT 2.0 raw GKG files | Media + Business | Free, no key | 15-min batches downloaded and filtered locally (Route B, v0.3.0). DOC API dormant: hard-429s from every IP class tested — `GDELT_DOC_API=1` re-enables |
| Hacker News (Algolia) | Technical | Free | Stories + comments, last 26h |
| Bluesky public search | Public | Free, **live-only** | No history — daily capture is the only option |
| Reddit | Public | Free tier (OAuth) or public JSON | **Terms review pending**; set `REDDIT_CLIENT_ID/SECRET` |
| Surveys (Edelman, Ipsos, Pew…) | Anchor | Free summaries | Manually entered into `config/surveys.yaml`, ~1 hr/wave |

Sources fail soft: an unavailable source is recorded in `source_status`, drops
out of its lens, and the lens publishes only if ≥60% of its sources reported.

## Layout

```
config/parameters.yaml   all thresholds, weights, PRIOR flags
config/companies.yaml    AI universe (~45 entities) + match aliases
config/surveys.yaml      survey anchors with metric families
src/store.py             SQLite schema (the contract — commit DB changes here)
src/rubric.py            scorer v0-lexicon (PRIOR stand-in for the LLM rubric)
src/collectors.py        one collector per source, fail-soft
src/aggregate.py         dedup, reach caps, author caps, weighted series
src/combine.py           lens blending, composite, survey gap
scripts/daily_update.py  collect → score → correct → aggregate → combine
scripts/build_dashboard.py  static docs/index.html (GitHub Pages-ready)
scripts/tone_backfill.py  5-year GDELT native-tone history (field + per company)
scripts/build_sentiment.py  static docs/sentiment.html (the 5-year tone view)
tests/test_core.py + test_tone_backfill.py  34 tests
```

## Run

```bash
python3 scripts/daily_update.py              # collect today + score + combine
python3 scripts/daily_update.py --reuse      # re-run pipeline on stored items
python3 scripts/daily_update.py --no-timelines  # skip writing GDELT tone rows
python3 scripts/backfill_gkg.py --from 2026-08-28   # history, budget-bounded, re-runnable
python3 scripts/backfill_gkg.py --from 2021-01-01 --force   # re-run days too (after term/scoring changes)
python3 scripts/build_dashboard.py           # -> docs/index.html
python3 scripts/tone_backfill.py             # 5y GDELT tone history, resumable
python3 scripts/build_sentiment.py           # -> docs/sentiment.html
python3 -m pytest tests/ -q                  # 34 tests
```

The dashboard shows field-level lens cards, a Trend section (composite band,
per-lens lines, GDELT tone panel — word-list measure, read day-to-day
change only), a Company trends overlay chart (add several companies; dashed
segments are LOW CONF days), and per-company score-history sparklines in
each drill-down.

A second page, `docs/sentiment.html` ("5-year GDELT tone"), shows GDELT's
**own** article tone (GKG V2Tone) for the AI field and each company over the
full backfilled window — a separate, independent series from the trust score:
read relative movement and company-vs-company gaps, never the absolute level
(known negative lean). It includes a share-of-AI-coverage view, 7-day rolling
smoothing, and dashed LOW CONF days (<5 articles). Per-day native sums
(tone×wordcount, wordcount, n) are kept in `data/tone_history.jsonl` so every
plotted point can be re-derived. Populated by the `tone-backfill` workflow
(manual dispatch, resumable, ~2 passes for 5 years).

## Known limitations (v0, stated not hidden)

1. **Lexicon scorer is a prior.** v0-lexicon cannot detect sarcasm, quotes of
   third parties, or subtle stance; `stance_type` is `unscored`. Replace with the
   LLM rubric only after per-source κ ≥ 0.7 on 400 hand-labelled items, and
   re-score a 30-day overlap window at switch.
2. **Bias terms are b = 0 priors.** All outputs PROVISIONAL; bands widened ×2.
   First survey calibration back-applies revised terms to history.
3. **Non-coverage:** with X excluded, the Public lens lacks a right-leaning US
   platform. Post-stratification cannot fix absent groups — the Public band is
   permanently wider, not corrected.
4. **Only Public is survey-anchored.** Other lenses are discourse indices.
5. **Bluesky has no history.** Day-one capture is mandatory; gaps are permanent.
6. GDELT GKG carries no audience figures: each outlet counts as one voice
   (reach = 1) until a better reach proxy is wired in.
7. **GDELT source switch (v0.3.0).** Media/Business data now comes from raw GKG
   files matched on title/URL/names/themes, not the DOC API's full-text index.
   Volumes and tone levels break comparability at the switchover; treat GKG
   tone as a fresh series from 2026-11-26. Backfilled days cover media +
   business lenses only (other sources are live-only).
8. **Term-list widening (v0.3.1).** A bare-'AI' title match (case-sensitive)
   was added after measurement showed ~2.6× media volume with clean precision
   — another level break in media/business volume and tone at the switch.
   Company-window fix: backfilled company scores computed before v0.3.1 leaked
   future days into the 7-day window; history is recomputed by re-backfill.

## Automation

`.github/workflows/daily.yml` runs tests + the pipeline at 06:00 UTC daily,
on every push to `src/`, `scripts/`, `config/` or `tests/`, and on manual
dispatch (the dashboard's "Update data now" button links there). The bot
commits the rebuilt dashboard; GitHub Pages serves `/docs`. `data/trust.db`
is **not** in git (it exceeds GitHub's 100 MB file limit and grows with
history) — day-to-day DB continuity is the rolling Actions cache
(`trust-db-*`, refreshed by every successful run).