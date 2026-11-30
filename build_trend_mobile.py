"""
Render a mobile-first trend filter dashboard from the scan JSON.

  python3 build_trend_mobile.py            # reads .codebuddy/all_scan.json
  python3 build_trend_mobile.py <json> <out.html>
"""
import json, sys, datetime
from collections import Counter

SRC = sys.argv[1] if len(sys.argv) > 1 else "/workspace/.codebuddy/all_scan.json"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/workspace/trend_mobile.html"

ROWS = json.load(open(SRC))
now = datetime.datetime.now(datetime.timezone.utc)
stamp = now.strftime("%b %d · %H:%M UTC")


def cls(st): return {"BULLISH": "bull", "BEARISH": "bear", "SIDEWAYS": "flat"}[st]


def fmt_px(p):
    if p >= 1000: return f"{p:,.2f}"
    if p >= 1: return f"{p:,.3f}"
    if p >= 0.01: return f"{p:.5f}"
    return f"{p:.7f}"


def fmt_vol(v):
    if v >= 1e9: return f"${v/1e9:.2f}B"
    if v >= 1e6: return f"${v/1e6:.1f}M"
    if v >= 1e3: return f"${v/1e3:.0f}K"
    return f"${v:.0f}"


def bar(score):
    pct = min(abs(score), 100)
    side = "r" if score >= 0 else "l"
    color = "var(--green)" if score > 0 else "var(--red)" if score < 0 else "var(--dim)"
    return (f'<div class="sb"><div class="sb-fill {side}" style="width:{pct/2}%;'
            f'background:{color}"></div><div class="sb-mid"></div></div>')


def factor_rows(fs):
    out = ""
    for f in fs:
        raw = f["raw"]; c = f["contribution"]
        tone = "pos" if raw > 0.15 else "neg" if raw < -0.15 else "neu"
        arrow = "▲" if raw > 0.15 else "▼" if raw < -0.15 else "▬"
        out += (f'<tr><td class="fn">{f["name"]}</td>'
                f'<td class="fsig {tone}">{arrow} {raw:+.2f}</td>'
                f'<td class="fdet">{f["detail"]}</td>'
                f'<td class="fc">{c:+.2f}</td></tr>')
    return out


def card(d):
    h, l, cf = d["htf"], d["ltf"], d["confluence"]
    sym = h["symbol"].replace("USDT", "")
    v = d.get("vol", 0)
    liq = "hi" if v >= 5e7 else "md" if v >= 1e6 else "lo"
    verdict = cf["verdict"].replace("EARLY ", "").replace(" / NO HTF SUPPORT", "")
    vt = "v-long" if "LONG" in verdict else "v-short" if "SHORT" in verdict else "v-flat"
    veto_h = any("Choppiness" in n for n in h["notes"])
    veto_l = any("Choppiness" in n for n in l["notes"])

    return f'''
<article class="card" data-h="{h["state"]}" data-l="{l["state"]}" data-vol="{int(v)}"
  data-sym="{sym.lower()}" data-score="{h["score"]:.1f}">
  <div class="chead">
    <div class="lhs">
      <h2 class="sym">{sym}</h2>
      <span class="meta">{fmt_px(l["price"])} · <i class="vol {liq}">{fmt_vol(v)}</i></span>
    </div>
    <div class="verdict {vt}">{verdict}</div>
  </div>

  <div class="tfs">
    <div class="tf {cls(h["state"])}">
      <div class="tfhead"><span class="tfl">1H</span>
        <span class="tfs2">{h["state"]}{" ⚠" if veto_h else ""}</span>
        <span class="tfn">{h["score"]:+.0f}</span></div>
      {bar(h["score"])}
      <div class="tfmeta">ADX {h["adx"]:.0f} · CHOP {h["chop"]:.0f} · ATR {h["atr_pct"]:.2f}%</div>
    </div>
    <div class="tf {cls(l["state"])}">
      <div class="tfhead"><span class="tfl">15M</span>
        <span class="tfs2">{l["state"]}{" ⚠" if veto_l else ""}</span>
        <span class="tfn">{l["score"]:+.0f}</span></div>
      {bar(l["score"])}
      <div class="tfmeta">ADX {l["adx"]:.0f} · CHOP {l["chop"]:.0f} · ATR {l["atr_pct"]:.2f}%</div>
    </div>
  </div>

  <details class="fac"><summary>Factors</summary>
    <div class="ftabs">
      <div class="ftab"><div class="ftitle">1H</div><table>{factor_rows(h["factors"])}</table></div>
      <div class="ftab"><div class="ftitle">15M</div><table>{factor_rows(l["factors"])}</table></div>
    </div>
    <div class="notes">{" · ".join(h["notes"] + l["notes"]) or "No vetoes triggered"}</div>
  </details>
</article>'''


hb = sum(1 for r in ROWS if r["htf"]["state"] == "BULLISH")
hr = sum(1 for r in ROWS if r["htf"]["state"] == "BEARISH")
hs = sum(1 for r in ROWS if r["htf"]["state"] == "SIDEWAYS")
al = sum(1 for r in ROWS if r["htf"]["state"] == "BULLISH" and r["ltf"]["state"] == "BULLISH")
as_ = sum(1 for r in ROWS if r["htf"]["state"] == "BEARISH" and r["ltf"]["state"] == "BEARISH")
liq = sum(1 for r in ROWS if r.get("vol", 0) >= 1e6)
liq10 = sum(1 for r in ROWS if r.get("vol", 0) >= 1e7)
n = len(ROWS)

# strongest readings for the top strip
top_bull = sorted([r for r in ROWS if r["htf"]["state"] == "BULLISH"],
                  key=lambda r: -r["htf"]["score"])[:8]
top_bear = sorted([r for r in ROWS if r["htf"]["state"] == "BEARISH"],
                  key=lambda r: r["htf"]["score"])[:8]


def strip(rows, tone, label):
    o = ""
    for r in rows:
        s = r["htf"]["symbol"].replace("USDT", "")
        o += f'<div class="mv {tone}"><span class="mvs">{s}</span><span class="mvv">{r["htf"]["score"]:+.0f}</span></div>'
    return f'<div class="strip"><div class="stl">{label}</div><div class="mvwrap">{o}</div></div>'


html = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0a0c10">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<title>Trend Filter</title>
<style>
:root{{--bg:#0a0c10;--panel:#11151c;--line:#222a36;--txt:#e6ecf5;--dim:#7d8899;
  --green:#22c55e;--red:#ef4444;--amber:#f59e0b;--blue:#3b82f6;--r:14px;
  --safe-b:env(safe-area-inset-bottom,0px)}}
*{{box-sizing:border-box;margin:0;padding:0;-webkit-tap-highlight-color:transparent}}
html{{-webkit-text-size-adjust:100%}}
body{{background:var(--bg);color:var(--txt);
  font-family:ui-monospace,"SF Mono",Menlo,Consolas,monospace;
  font-size:14px;line-height:1.4;min-height:100vh;
  padding-bottom:calc(76px + var(--safe-b));-webkit-font-smoothing:antialiased}}

.top{{position:sticky;top:0;z-index:30;background:rgba(10,12,16,.94);
  backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
  border-bottom:1px solid var(--line);padding:calc(10px + env(safe-area-inset-top,0px)) 16px 10px}}
.thead{{display:flex;align-items:center;gap:9px}}
.dot{{width:7px;height:7px;border-radius:50%;background:var(--green);flex:none;
  box-shadow:0 0 0 0 rgba(34,197,94,.6);animation:pulse 2s infinite}}
@keyframes pulse{{70%{{box-shadow:0 0 0 8px rgba(34,197,94,0)}}100%{{box-shadow:0 0 0 0 rgba(34,197,94,0)}}}}
h1{{font-size:16px;font-weight:600;letter-spacing:-.2px}}
.tstamp{{margin-left:auto;font-size:11px;color:var(--dim);font-variant-numeric:tabular-nums}}

.hero{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:11px}}
.hs{{background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:9px 10px}}
.hs .k{{font-size:9px;color:var(--dim);letter-spacing:.7px;text-transform:uppercase}}
.hs .v{{font-size:20px;font-weight:600;letter-spacing:-.6px;margin-top:2px;font-variant-numeric:tabular-nums}}
.hs .d{{font-size:9.5px;color:var(--dim);margin-top:1px}}
.g{{color:var(--green)}} .r{{color:var(--red)}} .y{{color:var(--amber)}}

.strips{{padding:12px 12px 0;display:flex;flex-direction:column;gap:9px}}
.strip{{background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:9px 11px}}
.stl{{font-size:9px;letter-spacing:.7px;color:var(--dim);text-transform:uppercase;margin-bottom:7px}}
.mvwrap{{display:flex;flex-wrap:wrap;gap:5px}}
.mv{{display:flex;align-items:center;gap:5px;padding:4px 8px;border-radius:6px;
  font-size:11px;border:1px solid}}
.mv.bull{{background:#0b2417;border-color:#1b5e35;color:var(--green)}}
.mv.bear{{background:#28100f;border-color:#7a2020;color:var(--red)}}
.mvv{{font-variant-numeric:tabular-nums;opacity:.85}}

.railwrap{{position:relative;-webkit-mask-image:linear-gradient(90deg,#000 0,#000 88%,transparent 100%);
  mask-image:linear-gradient(90deg,#000 0,#000 88%,transparent 100%)}}
.rail{{display:flex;gap:7px;overflow-x:auto;scrollbar-width:none;
  padding:11px 16px 0;margin:0 -16px;-webkit-overflow-scrolling:touch}}
.rail::-webkit-scrollbar{{display:none}}
.rail::after{{content:"";flex:none;width:12px}}
.chip{{flex:none;background:var(--panel);border:1px solid var(--line);color:var(--dim);
  padding:8px 14px;border-radius:20px;font:inherit;font-size:12px;letter-spacing:.2px;
  cursor:pointer;transition:.15s;white-space:nowrap;min-height:36px;
  display:inline-flex;align-items:center;gap:5px}}
.chip:active{{transform:scale(.96)}}
.chip.on{{background:#1a2534;color:var(--txt);border-color:var(--blue);
  box-shadow:inset 0 0 0 1px rgba(59,130,246,.35)}}
.chip .n{{font-size:10px;opacity:.65;font-variant-numeric:tabular-nums}}

.searchrow{{display:flex;gap:8px;margin-top:9px}}
.search{{flex:1;background:var(--panel);border:1px solid var(--line);color:var(--txt);
  font:inherit;font-size:13px;padding:9px 14px;border-radius:10px;outline:none;min-height:40px}}
.search:focus{{border-color:var(--blue)}}
.search::placeholder{{color:#4a5566}}

#list{{padding:12px 12px 0;display:flex;flex-direction:column;gap:11px}}
.card{{background:linear-gradient(180deg,#11151c 0%,#0d1015 100%);
  border:1px solid var(--line);border-radius:var(--r);padding:13px 13px 12px;
  position:relative;overflow:hidden}}
.card::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--amber)}}
.card[data-h="BULLISH"]::before{{background:var(--green)}}
.card[data-h="BEARISH"]::before{{background:var(--red)}}

.chead{{display:flex;align-items:flex-start;gap:8px;margin-bottom:10px}}
.lhs{{min-width:0;flex:1}}
.sym{{font-size:17px;font-weight:700;letter-spacing:-.3px;line-height:1.15}}
.meta{{font-size:11px;color:var(--dim);font-variant-numeric:tabular-nums;display:block;margin-top:2px}}
.vol{{font-style:normal;padding:1px 5px;border-radius:4px;font-size:9.5px;margin-left:3px}}
.vol.hi{{color:#8fc9a5;background:#12261a}}
.vol.md{{color:#a8975f;background:#211d10}}
.vol.lo{{color:#a08a8a;background:#241414}}
.verdict{{font-size:9.5px;padding:5px 8px;border-radius:6px;letter-spacing:.3px;
  font-weight:700;white-space:nowrap;border:1px solid;flex:none;text-align:center}}
.v-long{{color:var(--green);background:#0d2a18;border-color:#1b5e35}}
.v-short{{color:var(--red);background:#2a0f0f;border-color:#7a2020}}
.v-flat{{color:var(--dim);background:#1a1f28;border-color:#2a3340}}

.tfs{{display:flex;flex-direction:column;gap:7px}}
.tf{{border-radius:8px;padding:8px 10px;border:1px solid}}
.tf.bull{{background:#0b2417;border-color:#1b5e35}}
.tf.bear{{background:#28100f;border-color:#7a2020}}
.tf.flat{{background:#1a1a14;border-color:#4d4420}}
.tfhead{{display:flex;align-items:center;gap:7px;margin-bottom:6px}}
.tfl{{font-size:9px;color:var(--dim);letter-spacing:.6px;min-width:22px}}
.tfs2{{font-weight:700;font-size:11.5px;flex:1}}
.tf.bull .tfs2{{color:var(--green)}} .tf.bear .tfs2{{color:var(--red)}} .tf.flat .tfs2{{color:var(--amber)}}
.tfn{{font-size:12px;font-variant-numeric:tabular-nums;color:#c3ccd9}}
.sb{{height:5px;background:#12161d;border-radius:3px;position:relative;overflow:hidden}}
.sb-fill{{position:absolute;top:0;bottom:0;border-radius:3px}}
.sb-fill.r{{left:50%}} .sb-fill.l{{right:50%}}
.sb-mid{{position:absolute;left:50%;top:-1px;bottom:-1px;width:1px;background:#3a4454}}
.tfmeta{{font-size:9.5px;color:var(--dim);margin-top:5px;font-variant-numeric:tabular-nums}}

.fac{{margin-top:10px;border-top:1px solid var(--line);padding-top:9px}}
.fac summary{{font-size:11.5px;color:var(--dim);cursor:pointer;list-style:none;
  display:flex;align-items:center;gap:5px;user-select:none;min-height:24px}}
.fac summary::-webkit-details-marker{{display:none}}
.fac summary::before{{content:"▸";font-size:9px;transition:.15s}}
.fac[open] summary::before{{transform:rotate(90deg)}}
.ftabs{{margin-top:8px;display:flex;flex-direction:column;gap:10px}}
.ftitle{{font-size:9px;color:var(--blue);letter-spacing:.7px;margin-bottom:4px;text-transform:uppercase}}
table{{width:100%;border-collapse:collapse;font-size:11px}}
td{{text-align:left;padding:3px;border-bottom:1px solid #1a1f28;vertical-align:top}}
.fn{{color:#b8c2d0;white-space:nowrap;font-size:10.5px}}
.fsig{{font-variant-numeric:tabular-nums;white-space:nowrap;font-size:10.5px}}
.fsig.pos{{color:var(--green)}} .fsig.neg{{color:var(--red)}} .fsig.neu{{color:var(--dim)}}
.fdet{{color:var(--dim);font-size:10px;line-height:1.3}}
.fc{{text-align:right;color:var(--dim);font-variant-numeric:tabular-nums;white-space:nowrap;font-size:10.5px}}
.notes{{margin-top:9px;font-size:10.5px;color:var(--amber);background:#1a1608;border:1px solid #3d3410;
  border-radius:7px;padding:7px 9px;line-height:1.45}}

#empty{{text-align:center;padding:60px 20px;color:var(--dim);font-size:13px}}
footer{{padding:22px 16px 10px;font-size:11px;color:#5f6b7d;line-height:1.65}}
footer b{{color:#8b97a8}}
.hidden{{display:none!important}}

.tabs{{position:fixed;left:0;right:0;bottom:0;z-index:40;display:flex;
  background:rgba(13,16,21,.97);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);
  border-top:1px solid var(--line);padding-bottom:var(--safe-b)}}
.tabs a{{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;
  gap:3px;padding:9px 0 8px;color:var(--dim);text-decoration:none;font-size:10px;
  letter-spacing:.3px;min-height:56px}}
.tabs a.on{{color:var(--txt)}}
.tabs a.on .ic{{color:var(--blue)}}
.ic{{font-size:17px;line-height:1}}

@media(min-width:560px){{
  #list{{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));
    align-items:start;max-width:1100px;margin:0 auto}}
  .hero{{grid-template-columns:repeat(6,1fr)}}
  .tfs{{flex-direction:row}}
  .tf{{flex:1}}
}}
@media(prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style></head>
<body>

<header class="top">
  <div class="thead">
    <span class="dot"></span>
    <h1>Trend Filter</h1>
    <span class="tstamp">{stamp}</span>
  </div>

  <div class="hero">
    <div class="hs"><div class="k">1H Bull</div><div class="v g">{hb}</div><div class="d">{hb/n*100:.0f}% of {n}</div></div>
    <div class="hs"><div class="k">1H Bear</div><div class="v r">{hr}</div><div class="d">{hr/n*100:.0f}% of {n}</div></div>
    <div class="hs"><div class="k">Aligned L</div><div class="v g">{al}</div><div class="d">1H + 15M</div></div>
    <div class="hs"><div class="k">Aligned S</div><div class="v r">{as_}</div><div class="d">1H + 15M</div></div>
    <div class="hs"><div class="k">Sideways</div><div class="v y">{hs}</div><div class="d">1H flat</div></div>
    <div class="hs"><div class="k">Liquid</div><div class="v" style="color:#8fc9a5">{liq10}</div><div class="d">≥$10M of {liq}</div></div>
  </div>

  <div class="railwrap">
    <div class="rail" id="rail1">
      <button class="chip on" data-f="all">ALL <span class="n">{n}</span></button>
      <button class="chip" data-f="bull">1H BULL</button>
      <button class="chip" data-f="bear">1H BEAR</button>
      <button class="chip" data-f="alignL">ALIGNED LONG</button>
      <button class="chip" data-f="alignS">ALIGNED SHORT</button>
      <button class="chip" data-f="flat">SIDEWAYS</button>
    </div>
  </div>

  <div class="railwrap">
    <div class="rail" id="rail2">
      <button class="chip on" data-v="0">VOL ANY</button>
      <button class="chip" data-v="1000000">$1M+</button>
      <button class="chip" data-v="10000000">$10M+</button>
      <button class="chip" data-v="50000000">$50M+</button>
      <button class="chip" data-s="score">SORT SCORE</button>
      <button class="chip" data-s="vol">SORT VOL</button>
    </div>
  </div>

  <div class="searchrow">
    <input class="search" id="q" type="search" inputmode="search"
      placeholder="Search symbol…" autocomplete="off" autocorrect="off" spellcheck="false">
  </div>
</header>

<div class="strips">
{strip(top_bull, "bull", "▲ Strongest 1H Bullish")}
{strip(top_bear, "bear", "▼ Strongest 1H Bearish")}
</div>

<main id="list">
{"".join(card(r) for r in ROWS)}
<div id="empty" class="hidden">No pairs match this filter.</div>
</main>

<footer>
<b>Universe.</b> Every USDT-margined perpetual on Binance Futures with status TRADING — {n} pairs, 1H and 15M candles, 500 bars each.<br>
<b>Score.</b> Six weighted factors (EMA stack 24%, ADX/DMI 20%, EMA20 slope 16%, Supertrend 16%, MACD hist 14%, structure 10%) → normalised −100…+100. Above <b>+22</b> BULLISH, below <b>−22</b> BEARISH, between SIDEWAYS.<br>
<b>Regime veto.</b> Forced to SIDEWAYS when Choppiness &gt; 61.8 or ADX &lt; 18 regardless of score — the market isn't trending (⚠ marks a vetoed timeframe).<br>
<b>Confluence.</b> 1H sets bias, 15M sets timing. Only full agreement counts as aligned.<br>
<b>Liquidity warning.</b> Median 24h turnover across this universe is only ~$2.3M and 115 pairs sit under $1M. The volume filter defaults to ANY, so micro-caps appear next to majors — use $10M+ or $50M+ before treating anything as tradable. Not financial advice.
</footer>

<nav class="tabs">
  <a href="signals_mobile.html"><span class="ic">◆</span>Signals</a>
  <a href="trend_mobile.html" class="on"><span class="ic">▤</span>Trend</a>
</nav>

<script>
const list = document.getElementById('list');
const cards = [...list.querySelectorAll('.card')];
let F = 'all', VOL = 0, SORT = 'score', Q = '';

function apply(){{
  let n = 0;
  cards.forEach(c => {{
    const h = c.dataset.h, l = c.dataset.l, v = +c.dataset.vol, s = c.dataset.sym;
    let ok = true;
    if (F === 'bull') ok = h === 'BULLISH';
    else if (F === 'bear') ok = h === 'BEARISH';
    else if (F === 'flat') ok = h === 'SIDEWAYS';
    else if (F === 'alignL') ok = h === 'BULLISH' && l === 'BULLISH';
    else if (F === 'alignS') ok = h === 'BEARISH' && l === 'BEARISH';
    if (ok && VOL > 0) ok = v >= VOL;
    if (ok && Q) ok = s.includes(Q);
    c.classList.toggle('hidden', !ok);
    if (ok) n++;
  }});
  document.getElementById('empty').classList.toggle('hidden', n > 0);
}}

function sortCards(){{
  const arr = [...cards];
  arr.sort((a, b) => SORT === 'vol'
    ? (+b.dataset.vol) - (+a.dataset.vol)
    : (+b.dataset.score) - (+a.dataset.score));
  arr.forEach(c => list.appendChild(c));
}}

document.querySelectorAll('#rail1 .chip').forEach(b => b.addEventListener('click', () => {{
  document.querySelectorAll('#rail1 .chip').forEach(x => x.classList.remove('on'));
  b.classList.add('on'); F = b.dataset.f; apply();
  window.scrollTo({{ top: 0, behavior: 'smooth' }});
}}));
document.querySelectorAll('#rail2 .chip').forEach(b => b.addEventListener('click', () => {{
  if (b.dataset.v !== undefined) {{
    document.querySelectorAll('#rail2 .chip[data-v]').forEach(x => x.classList.remove('on'));
    b.classList.add('on'); VOL = +b.dataset.v;
  }} else {{
    document.querySelectorAll('#rail2 .chip[data-s]').forEach(x => x.classList.remove('on'));
    b.classList.add('on'); SORT = b.dataset.s; sortCards();
  }}
  apply();
}}));
document.getElementById('q').addEventListener('input', e => {{ Q = e.target.value.toLowerCase().trim(); apply(); }});

sortCards();
apply();
</script>
</body></html>'''

open(OUT, "w").write(html)
print(f"written {OUT} ({len(html):,} bytes) · {len(ROWS)} cards")
