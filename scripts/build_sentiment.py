"""Build docs/sentiment.html — the 5-year GDELT native-tone view.

Reads data/tone_history.jsonl (written by tone_backfill.py) and renders a
self-contained static page: per-company and AI-field tone lines with a
coverage-share view. Styling is imported from build_dashboard (single
source). Run:  python3 scripts/build_sentiment.py
"""
import sys, os, json, datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import yaml
from build_dashboard import CSS

ROOT = os.path.join(os.path.dirname(__file__), "..")
HISTORY = os.path.join(ROOT, "data", "tone_history.jsonl")
OUT = os.path.join(ROOT, "docs", "sentiment.html")

DEFAULT_COMPANIES = ["openai", "anthropic", "google_deepmind", "meta_ai", "microsoft"]

JS = r"""
const D = window.__DATA__;
const COLORS = ['#5b8dd9','#d9a441','#3fb27f','#b07fd9','#e05d5d','#4fc3c7','#e08cb4','#9db35f'];
const ST = {sel: [], metric: 'tone', smooth: true, baseline: true};
const LOW_N = 5;   // day-level flag: fewer than 5 articles = LOW CONF (dashed)

function esc(s){return (s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function save(){try{localStorage.setItem('st.view',JSON.stringify({sel:ST.sel,metric:ST.metric,smooth:ST.smooth,baseline:ST.baseline}))}catch(e){}}
function restore(){
  try{const v=JSON.parse(localStorage.getItem('st.view')||'null');
    if(v){ST.sel=v.sel||[];ST.metric=v.metric||'tone';ST.smooth=v.smooth!==false;ST.baseline=v.baseline!==false;return;}}catch(e){}
  ST.sel=(D.defaults||[]).slice();
}
/* trailing mean over the last k available points (sparse companies have
   calendar gaps; point-based rolling is used and stated in the method note) */
function roll(hist, k, f){
  const out=[];
  for(let i=0;i<hist.length;i++){
    const w=hist.slice(Math.max(0,i-k+1),i+1);
    const v=w.reduce((s,p)=>s+f(p),0)/w.length;
    out.push([hist[i][0],v,hist[i][2]]);
  }
  return out;
}
const toneOf = p=>p[1];
const shareOf = p=>p[3];   // precomputed server-side share %
function seriesFor(cid){
  const h = cid==='__field' ? D.field : (D.companies[cid]||{}).hist || [];
  const pts = ST.metric==='tone' ? h.map(p=>[p[0],p[1],p[2]]) : h.map(p=>[p[0],p[3],p[2]]);
  return ST.smooth ? roll(pts,7,p=>p[1]) : pts;
}
function draw(){
  const box=document.getElementById('chart');
  const sel=ST.sel.filter(c=>D.companies[c]);
  const showField = ST.metric==='tone' && ST.baseline && D.field.length>1;
  if(sel.length===0 && !showField){box.innerHTML='<div class="mut" style="font-size:12px">No companies selected — use the dropdown above.</div>';return;}
  const series=sel.map((c,i)=>({cid:c,name:D.companies[c].name,col:COLORS[i%COLORS.length],pts:seriesFor(c)}));
  if(showField) series.unshift({cid:'__field',name:'AI field (all coverage)',col:'#8b94a1',pts:seriesFor('__field')});
  const days=[...new Set(series.flatMap(s=>s.pts.map(p=>p[0])))].sort();
  if(days.length<2){box.innerHTML='<div class="mut" style="font-size:12px">The view populates once 2+ days are backfilled.</div>';return;}
  const vals=series.flatMap(s=>s.pts.map(p=>p[1]));
  let lo=Math.min(...vals), hi=Math.max(...vals);
  if(ST.metric==='tone'){const m=Math.max(Math.abs(lo),Math.abs(hi),0.5); lo=-m; hi=m;}
  const span=(hi-lo)||1;
  const W=680,H=240,pad=38;
  const X=i=>pad+i/(days.length-1)*(W-2*pad);
  const Y=v=>H-pad-((v-lo)/span)*(H-2*pad);
  const idx=Object.fromEntries(days.map((d,i)=>[d,i]));
  let s=`<svg viewBox="0 0 ${W} ${H}" style="width:100%;background:var(--panel);border:1px solid var(--line);border-radius:10px">`;
  if(ST.metric==='tone'&&lo<0&&hi>0)
    s+=`<line x1="${pad}" y1="${Y(0)}" x2="${W-pad}" y2="${Y(0)}" stroke="#3a414d" stroke-dasharray="2 3"/>`;
  for(const sr of series){
    const pts=sr.pts.filter(p=>p[0] in idx);
    if(sr.cid==='__field'){
      if(pts.length>1) s+=`<polyline points="${pts.map(p=>X(idx[p[0]]).toFixed(1)+','+Y(p[1]).toFixed(1)).join(' ')}" fill="none" stroke="${sr.col}" stroke-width="1.2" opacity="0.8"/>`;
      continue;
    }
    let run=pts.length?[pts[0]]:[];
    for(let k=1;k<pts.length;k++){
      const lowA=run[run.length-1][2]<LOW_N, lowB=pts[k][2]<LOW_N;
      if(lowA===lowB){run.push(pts[k]);}
      else{s+=seg(run,sr.col);run=[run[run.length-1],pts[k]];}
    }
    s+=seg(run,sr.col);
  }
  function seg(run,col){
    if(run.length<2) return '';
    const dash=run[0][2]<LOW_N?' stroke-dasharray="4 3" opacity="0.55"':'';
    return `<polyline points="${run.map(p=>X(idx[p[0]]).toFixed(1)+','+Y(p[1]).toFixed(1)).join(' ')}" fill="none" stroke="${col}" stroke-width="1.7"${dash}/>`;
  }
  const fmt=v=>ST.metric==='tone'?v.toFixed(1):v.toFixed(1)+'%';
  s+=`<text x="6" y="${Y(hi)+4}" fill="#8b94a1" font-size="10">${fmt(hi)}</text>`;
  s+=`<text x="6" y="${Y(lo)+4}" fill="#8b94a1" font-size="10">${fmt(lo)}</text>`;
  s+=`<text x="${X(0)}" y="${H-8}" fill="#8b94a1" font-size="10">${days[0]}</text>`;
  s+=`<text x="${X(days.length-1)-60}" y="${H-8}" fill="#8b94a1" font-size="10">${days[days.length-1]}</text>`;
  s+='</svg>';
  const leg=series.map(sr=>`<span style="color:${sr.col}">— ${esc(sr.name)}</span>`).join(' · ');
  box.innerHTML=s+'<div class="mut" style="font-size:12px;margin-top:6px">'+leg
    +' · <span style="opacity:.7">dashed = LOW CONF day (&lt;'+LOW_N+' articles)</span></div>';
}
function controls(){
  const el=document.getElementById('controls');
  const opts=Object.keys(D.companies).filter(c=>!ST.sel.includes(c))
    .sort((a,b)=>D.companies[a].name.localeCompare(D.companies[b].name))
    .map(c=>`<option value="${c}">${esc(D.companies[c].name)}</option>`).join('');
  let h='<div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:8px">';
  h+=`<select id="stadd" style="background:var(--panel);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:6px 10px;font-size:13px"><option value="">+ Add a company…</option>${opts}</select>`;
  ST.sel.forEach((c,i)=>{if(D.companies[c]) h+=`<span class="badge" style="background:#222a35;color:${COLORS[i%COLORS.length]};cursor:pointer;font-size:11px;padding:4px 9px" data-c="${c}" title="Click to remove">${esc(D.companies[c].name)} &times;</span>`;});
  h+='</div><div style="display:flex;flex-wrap:wrap;gap:14px;align-items:center;font-size:12px;color:var(--mut);margin-bottom:8px">';
  h+=`<label><input type="checkbox" id="stsmooth" ${ST.smooth?'checked':''}> 7-day rolling mean</label>`;
  h+=`<label><input type="checkbox" id="stbase" ${ST.baseline?'checked':''} ${ST.metric!=='tone'?'disabled':''}> AI-field baseline</label>`;
  h+=`<span>View: <a href="#" id="mtone" style="color:${ST.metric==='tone'?'#e6e9ee':'var(--acc)'};font-weight:${ST.metric==='tone'?'700':'400'}">tone</a> | <a href="#" id="mshare" style="color:${ST.metric==='share'?'#e6e9ee':'var(--acc)'};font-weight:${ST.metric==='share'?'700':'400'}">share of AI coverage</a></span>`;
  h+='</div>';
  el.innerHTML=h;
  document.getElementById('stadd').onchange=e=>{if(e.target.value){ST.sel.push(e.target.value);save();controls();draw();}};
  el.querySelectorAll('span.badge[data-c]').forEach(b=>b.onclick=()=>{ST.sel=ST.sel.filter(x=>x!==b.dataset.c);save();controls();draw();});
  document.getElementById('stsmooth').onchange=e=>{ST.smooth=e.target.checked;save();draw();};
  document.getElementById('stbase').onchange=e=>{ST.baseline=e.target.checked;save();draw();};
  document.getElementById('mtone').onclick=e=>{e.preventDefault();ST.metric='tone';save();controls();draw();};
  document.getElementById('mshare').onclick=e=>{e.preventDefault();ST.metric='share';save();controls();draw();};
}
function render(){
  if(!D.days){document.getElementById('chart').innerHTML='<div class="note">No tone history yet — run the tone-backfill workflow (see the button above). It is resumable: each pass processes oldest-missing-first within its time budget.</div>';return;}
  restore();
  controls();
  draw();
}
document.addEventListener('DOMContentLoaded',render);
"""

NOTE = """<b>What this is.</b> GDELT's <i>own</i> article tone (GKG v2.1 V2Tone,
computed by GDELT at ingest over full article text), aggregated daily for all
AI-relevant coverage and for coverage mentioning each company. It is
<b>not</b> the tracker trust score (v0-lexicon direction, 0&ndash;100) — a
separate, independent series in the INDICATIVE layer.<br><br>
<b>How to read it.</b> GDELT tone is a word-list measure with a known
negative lean: read <b>relative movement</b> and <b>company-vs-company gaps</b>,
never the absolute level. Company series are title-matched mentions within
AI-relevant coverage; an article can count toward several companies, and
untitled articles count toward the field only. Share of AI coverage =
company articles &divide; all AI-coverage articles that day. Dashed segments
are days with fewer than 5 articles. Rolling means are trailing over the last
7 available days.<br><br>
<b>Source.</b> Raw GKG files (data.gdeltproject.org), 96 batches/day fetched
in parallel — the DOC API is unusable (hard rate-limits from every IP class
tested, 2026-11). The AI-relevance term set is fixed for the whole window, so
this view has no term-change level breaks (unlike the tracker media series).
Per-day native sums (tone&times;wordcount, wordcount, n) are kept in
<code>data/tone_history.jsonl</code> for full re-aggregation."""


def load_rows(path):
    rows = {}
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    r = json.loads(line)
                    rows[r["day"]] = r
    return rows


def summarise(rows):
    """rows -> page data. Daily tone = tw/w derived here; company share of
    AI coverage (%) precomputed per day. Days with n=0 are omitted."""
    field, companies = [], {}
    for day in sorted(rows):
        r = rows[day]
        f = r.get("field", {})
        fn = f.get("n", 0)
        if fn:
            field.append([day, round(f["tw"] / f["w"], 2) if f.get("w") else 0.0, fn])
        for cid, a in r.get("co", {}).items():
            if a.get("n"):
                tone = round(a["tw"] / a["w"], 2) if a.get("w") else 0.0
                share = round(100.0 * a["n"] / fn, 2) if fn else 0.0
                companies.setdefault(cid, []).append([day, tone, a["n"], share])
    return field, companies


def build(history=HISTORY, out=OUT):
    rows = load_rows(history)
    field, co_series = summarise(rows)
    with open(os.path.join(ROOT, "config", "companies.yaml")) as f:
        names = {c["id"]: c["name"] for c in yaml.safe_load(f)["companies"]}
    companies = {cid: {"name": names.get(cid, cid), "hist": hist}
                 for cid, hist in co_series.items()}
    # defaults: preferred majors that actually have data, topped up by volume
    preferred = [c for c in DEFAULT_COMPANIES if c in companies]
    if len(preferred) < 4:
        by_vol = sorted((c for c in companies if c not in preferred),
                        key=lambda c: -sum(p[2] for p in companies[c]["hist"]))
        preferred += by_vol[: 4 - len(preferred)]
    generated = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")
    days_covered = f"{len(rows)} days ({min(rows)} → {max(rows)})" if rows else "none"
    data = {"generated": generated, "days": len(rows), "field": field,
            "companies": companies, "defaults": preferred}
    html = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Sentiment — 5-year GDELT tone</title><style>{CSS}</style></head><body><div class="wrap">
<h1>AI Sentiment — 5-year GDELT tone
<a class="btn" href="index.html">&larr; Trust tracker</a>
<a class="btn" href="https://github.com/ahow/ai-trust-tracker/actions/workflows/tone-backfill.yml" target="_blank" rel="noopener">&#10227; Extend backfill</a></h1>
<div class="sub">Built {generated} · coverage: {days_covered} · GDELT native tone, INDICATIVE layer —
read relative movement, never the absolute level (negative lean)</div>
<div id="controls"></div>
<div id="chart"></div>
<div class="note">{NOTE}</div>
</div><script>window.__DATA__={json.dumps(data, separators=(",", ":"))};</script><script>{JS}</script>
</body></html>"""
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write(html)
    print(f"sentiment view -> {out} ({len(html):,} bytes; {days_covered})")
    return out


if __name__ == "__main__":
    build()
