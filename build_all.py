import json, datetime
from collections import Counter

ROWS = json.load(open("/workspace/.codebuddy/all_scan.json"))
now = datetime.datetime.now(datetime.timezone.utc)
stamp = now.strftime("%Y-%m-%d %H:%M UTC")

def cls(st): return {"BULLISH":"bull","BEARISH":"bear","SIDEWAYS":"flat"}[st]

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
    return f'<div class="sb"><div class="sb-fill {side}" style="width:{pct/2}%;background:{color}"></div><div class="sb-mid"></div></div>'

def factor_rows(fs):
    out = ""
    for f in fs:
        raw = f["raw"]; c = f["contribution"]
        tone = "pos" if raw > 0.15 else "neg" if raw < -0.15 else "neu"
        arrow = "▲" if raw > 0.15 else "▼" if raw < -0.15 else "▬"
        out += f'<tr><td class="fn">{f["name"]}</td><td class="fsig {tone}">{arrow} {raw:+.2f}</td><td class="fdet">{f["detail"]}</td><td class="fc">{c:+.2f}</td></tr>'
    return out

def pill(st, score, lbl, notes):
    veto = ' <span class="veto">VETO</span>' if any("Choppiness" in n for n in notes) else ''
    return f'''<div class="pill {cls(st)}"><span class="plabel">{lbl}</span><span class="pstate">{st}{veto}</span><span class="pscore">{score:+.0f}</span></div>'''

def card(d, rank):
    h, l, cf = d["htf"], d["ltf"], d["confluence"]
    sym = h["symbol"].replace("USDT","")
    vt = "v-long" if "LONG" in cf["verdict"] else "v-short" if "SHORT" in cf["verdict"] else "v-flat"
    v = d.get("vol", 0)
    liq = "hi" if v >= 5e7 else "md" if v >= 1e6 else "lo"
    short = cf["verdict"].replace("EARLY ","").replace(" / NO HTF SUPPORT","")
    return f'''
<div class="card" data-h="{h['state']}" data-l="{l['state']}" data-vol="{int(v)}" data-sym="{sym.lower()}" data-score="{h['score']:.1f}">
  <div class="chead">
    <div class="symwrap"><span class="sym">{sym}<span class="perp">PERP</span></span>
      <span class="px">{fmt_px(l['price'])} <i class="vol {liq}">{fmt_vol(v)}</i></span></div>
    <div class="verdict {vt}">{short}</div>
  </div>
  <div class="pills">{pill(h['state'],h['score'],'1H',h['notes'])}{pill(l['state'],l['score'],'15M',l['notes'])}</div>
  <div class="bars">
    <div class="brow"><span class="btag">1H</span>{bar(h['score'])}<span class="bnum">{h['score']:+.1f}</span></div>
    <div class="brow"><span class="btag">15M</span>{bar(l['score'])}<span class="bnum">{l['score']:+.1f}</span></div>
  </div>
  <div class="metrics">
    <div class="m"><span class="ml">ADX</span><span class="mv">{h['adx']:.0f}<i> / {l['adx']:.0f}</i></span></div>
    <div class="m"><span class="ml">CHOP</span><span class="mv">{h['chop']:.0f}<i> / {l['chop']:.0f}</i></span></div>
    <div class="m"><span class="ml">ATR%</span><span class="mv">{h['atr_pct']:.2f}<i> / {l['atr_pct']:.2f}</i></span></div>
    <div class="m"><span class="ml">STR</span><span class="mv sm">{h['strength'][:4]}<i> / {l['strength'][:4]}</i></span></div>
  </div>
  <details class="fac"><summary>Factors</summary>
    <div class="ftabs">
      <div class="ftab"><div class="ftitle">1H factors</div><table>{factor_rows(h['factors'])}</table></div>
      <div class="ftab"><div class="ftitle">15M factors</div><table>{factor_rows(l['factors'])}</table></div>
    </div>
    <div class="notes">{" · ".join(h['notes']+l['notes']) or "No vetoes triggered"}</div>
  </details>
</div>'''

def cnt(k):
    c = Counter(r[k]["state"] for r in ROWS)
    return c["BULLISH"], c["BEARISH"], c["SIDEWAYS"]

hb, hr, hs = cnt("htf")
lb, lr, ls = cnt("ltf")
al = sum(1 for r in ROWS if r["htf"]["state"]=="BULLISH" and r["ltf"]["state"]=="BULLISH")
as_ = sum(1 for r in ROWS if r["htf"]["state"]=="BEARISH" and r["ltf"]["state"]=="BEARISH")
nt = sum(1 for r in ROWS if r["htf"]["state"]=="SIDEWAYS" and r["ltf"]["state"]=="SIDEWAYS")
liq = sum(1 for r in ROWS if r.get("vol",0) >= 1e6)
n = len(ROWS)

# top movers by score for the strip
top_bull = sorted([r for r in ROWS if r["htf"]["state"]=="BULLISH"], key=lambda r:-r["htf"]["score"])[:6]
top_bear = sorted([r for r in ROWS if r["htf"]["state"]=="BEARISH"], key=lambda r:r["htf"]["score"])[:6]

def strip(rows, tone):
    o = ""
    for r in rows:
        s = r["htf"]["symbol"].replace("USDT","")
        o += f'<div class="mv-item {tone}"><span class="mv-s">{s}</span><span class="mv-v">{r["htf"]["score"]:+.0f}</span></div>'
    return o

html = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Crypto Trend Filter — All Binance Futures</title>
<style>
:root{{--bg:#0a0c10;--panel:#11151c;--line:#222a36;--txt:#e6ecf5;--dim:#7d8899;
  --green:#22c55e;--red:#ef4444;--amber:#f59e0b;--blue:#3b82f6;--radius:12px}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:radial-gradient(1200px 600px at 80% -10%,#152030 0%,var(--bg) 55%);
  color:var(--txt);font-family:ui-monospace,"SF Mono",Menlo,Consolas,monospace;
  padding:22px 20px 60px;min-height:100vh;-webkit-font-smoothing:antialiased}}
header{{max-width:1560px;margin:0 auto 18px;display:flex;justify-content:space-between;
  align-items:flex-end;flex-wrap:wrap;gap:14px;border-bottom:1px solid var(--line);padding-bottom:16px}}
h1{{font-size:20px;letter-spacing:-.3px;font-weight:600;display:flex;align-items:center;gap:10px}}
.dot{{width:8px;height:8px;border-radius:50%;background:var(--green);animation:pulse 2s infinite}}
@keyframes pulse{{70%{{box-shadow:0 0 0 9px rgba(34,197,94,0)}}100%{{box-shadow:0 0 0 0 rgba(34,197,94,0)}}}}
.sub{{color:var(--dim);font-size:11px;margin-top:5px;letter-spacing:.3px}}
.hmeta{{text-align:right;font-size:11px;color:var(--dim);line-height:1.7}}
.hmeta b{{color:var(--txt);font-weight:500}}

.sum{{max-width:1560px;margin:0 auto 14px;display:grid;grid-template-columns:repeat(auto-fit,minmax(132px,1fr));gap:10px}}
.scard{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:11px 13px}}
.scard .k{{font-size:9px;color:var(--dim);letter-spacing:.8px;text-transform:uppercase}}
.scard .v{{font-size:21px;font-weight:600;margin-top:5px;letter-spacing:-.5px}}
.scard .d{{font-size:9px;margin-top:3px;color:var(--dim)}}
.g{{color:var(--green)}} .r{{color:var(--red)}} .y{{color:var(--amber)}}

.strips{{max-width:1560px;margin:0 auto 16px;display:grid;grid-template-columns:1fr 1fr;gap:10px}}
.strip{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px}}
.strip .st{{font-size:9px;letter-spacing:.8px;color:var(--dim);text-transform:uppercase;margin-bottom:8px}}
.mvwrap{{display:flex;flex-wrap:wrap;gap:6px}}
.mv-item{{display:flex;align-items:center;gap:5px;padding:3px 8px;border-radius:5px;font-size:10px;border:1px solid}}
.mv-item.bull{{background:#0b2417;border-color:#1b5e35;color:var(--green)}}
.mv-item.bear{{background:#28100f;border-color:#7a2020;color:var(--red)}}
.mv-v{{font-variant-numeric:tabular-nums;opacity:.85}}

.toolbar{{max-width:1560px;margin:0 auto 10px;display:flex;gap:7px;flex-wrap:wrap;align-items:center}}
.tbtn{{background:var(--panel);border:1px solid var(--line);color:var(--dim);padding:6px 12px;
  border-radius:18px;font:inherit;font-size:10.5px;cursor:pointer;transition:.15s;letter-spacing:.4px}}
.tbtn:hover{{color:var(--txt);border-color:#33415c}}
.tbtn.on{{background:#1c2533;color:var(--txt);border-color:#3b82f6;box-shadow:0 0 0 1px #3b82f655}}
.search{{background:var(--panel);border:1px solid var(--line);color:var(--txt);font:inherit;
  font-size:11px;padding:6px 12px;border-radius:18px;outline:none;width:130px}}
.search:focus{{border-color:#3b82f6}}
.search::placeholder{{color:#4a5566}}
.toolbar2{{max-width:1560px;margin:0 auto 14px;display:flex;gap:7px;flex-wrap:wrap;align-items:center}}
.lbl{{font-size:9px;color:var(--dim);letter-spacing:.6px;margin-right:2px}}
.legend{{margin-left:auto;font-size:9.5px;color:var(--dim);display:flex;gap:12px;align-items:center}}
.legend span{{display:flex;align-items:center;gap:4px}}
.sw{{width:16px;height:3px;border-radius:2px;display:inline-block}}

#grid{{max-width:1560px;margin:0 auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));
  gap:11px;align-items:start}}
.card{{background:linear-gradient(180deg,var(--panel) 0%,#0e1218 100%);border:1px solid var(--line);
  border-radius:var(--radius);padding:13px;transition:.18s;position:relative;overflow:hidden}}
.card:hover{{border-color:#33415c;transform:translateY(-1px)}}
.card::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:2px;background:var(--amber)}}
.card[data-h="BULLISH"]::before{{background:var(--green)}}
.card[data-h="BEARISH"]::before{{background:var(--red)}}

.chead{{display:flex;justify-content:space-between;align-items:flex-start;gap:6px;margin-bottom:10px}}
.symwrap{{display:flex;flex-direction:column;gap:2px;min-width:0}}
.sym{{font-size:13.5px;font-weight:600;display:flex;align-items:center;gap:5px}}
.perp{{font-size:7px;color:var(--dim);border:1px solid #2c3648;border-radius:3px;padding:1px 3px;letter-spacing:.3px;font-weight:400}}
.px{{font-size:10.5px;color:var(--dim);font-variant-numeric:tabular-nums}}
.vol{{font-style:normal;margin-left:4px;padding:1px 4px;border-radius:3px;font-size:9px}}
.vol.hi{{color:#8fc9a5;background:#12261a}}
.vol.md{{color:#a8975f;background:#211d10}}
.vol.lo{{color:#8a6a6a;background:#241414}}
.verdict{{font-size:8.5px;padding:4px 7px;border-radius:5px;letter-spacing:.3px;font-weight:600;
  white-space:nowrap;border:1px solid;max-width:135px;overflow:hidden;text-overflow:ellipsis}}
.v-long{{color:var(--green);background:#0d2a18;border-color:#1b5e35}}
.v-short{{color:var(--red);background:#2a0f0f;border-color:#7a2020}}
.v-flat{{color:var(--dim);background:#1a1f28;border-color:#2a3340}}

.pills{{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-bottom:9px}}
.pill{{border-radius:7px;padding:7px 9px;display:flex;align-items:center;gap:5px;border:1px solid;font-size:10px;min-width:0}}
.pill.bull{{background:#0b2417;border-color:#1b5e35}}
.pill.bear{{background:#28100f;border-color:#7a2020}}
.pill.flat{{background:#1a1a14;border-color:#4d4420}}
.plabel{{font-size:8.5px;color:var(--dim);letter-spacing:.5px;min-width:20px}}
.pstate{{font-weight:600;font-size:9.5px;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.pill.bull .pstate{{color:var(--green)}} .pill.bear .pstate{{color:var(--red)}} .pill.flat .pstate{{color:var(--amber)}}
.pscore{{font-size:10px;font-variant-numeric:tabular-nums;color:var(--dim)}}
.veto{{font-size:7px;color:var(--amber);border:1px solid #6b5a1e;background:#2a2410;border-radius:3px;padding:0 3px}}
.bars{{display:flex;flex-direction:column;gap:5px;margin-bottom:10px}}
.brow{{display:flex;align-items:center;gap:7px}}
.btag{{font-size:8.5px;color:var(--dim);min-width:20px}}
.sb{{flex:1;height:4px;background:#1a1f28;border-radius:2px;position:relative;overflow:hidden}}
.sb-fill{{position:absolute;top:0;bottom:0;border-radius:2px}}
.sb-fill.r{{left:50%}} .sb-fill.l{{right:50%}}
.sb-mid{{position:absolute;left:50%;top:-1px;bottom:-1px;width:1px;background:#3a4454}}
.bnum{{font-size:9px;color:var(--dim);min-width:33px;text-align:right;font-variant-numeric:tabular-nums}}
.metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;padding-top:9px;border-top:1px solid var(--line)}}
.m{{display:flex;flex-direction:column;gap:2px;min-width:0}}
.ml{{font-size:7.5px;color:var(--dim);letter-spacing:.6px}}
.mv{{font-size:10px;font-variant-numeric:tabular-nums;color:#c3ccd9}}
.mv i{{color:var(--dim);font-style:normal;font-size:9px}}
.mv.sm{{font-size:8.5px}}
.fac{{margin-top:9px;border-top:1px solid var(--line);padding-top:8px}}
.fac summary{{font-size:9.5px;color:var(--dim);cursor:pointer;letter-spacing:.3px;list-style:none;
  display:flex;align-items:center;gap:4px;user-select:none}}
.fac summary::-webkit-details-marker{{display:none}}
.fac summary::before{{content:"▸";font-size:8px;transition:.15s}}
.fac[open] summary::before{{transform:rotate(90deg)}}
.fac summary:hover{{color:var(--txt)}}
.ftabs{{margin-top:8px;display:flex;flex-direction:column;gap:9px}}
.ftitle{{font-size:8.5px;color:var(--blue);letter-spacing:.7px;margin-bottom:3px;text-transform:uppercase}}
table{{width:100%;border-collapse:collapse;font-size:9.5px}}
td{{text-align:left;padding:2.5px 3px;border-bottom:1px solid #1a1f28;vertical-align:top}}
.fn{{color:#b8c2d0;white-space:nowrap}} .fsig{{font-variant-numeric:tabular-nums;white-space:nowrap}}
.fsig.pos{{color:var(--green)}} .fsig.neg{{color:var(--red)}} .fsig.neu{{color:var(--dim)}}
.fdet{{color:var(--dim);font-size:8.5px;line-height:1.25}}
.fc{{text-align:right;color:var(--dim);font-variant-numeric:tabular-nums;white-space:nowrap}}
.notes{{margin-top:8px;font-size:8.5px;color:var(--amber);background:#1a1608;border:1px solid #3d3410;
  border-radius:5px;padding:5px 7px;line-height:1.45}}
#empty{{grid-column:1/-1;text-align:center;padding:50px;color:var(--dim);font-size:12px}}
footer{{max-width:1560px;margin:26px auto 0;padding-top:14px;border-top:1px solid var(--line);
  font-size:10px;color:var(--dim);line-height:1.8}}
footer b{{color:#9aa6b6}}
.hidden{{display:none!important}}
@media(max-width:700px){{body{{padding:14px 10px 40px}}#grid{{grid-template-columns:1fr}}.strips{{grid-template-columns:1fr}}}}
</style></head>
<body>

<header>
  <div>
    <h1><span class="dot"></span>Crypto Trend Filter Engine</h1>
    <div class="sub">ALL BINANCE USDT PERPETUAL FUTURES · 1H BIAS + 15M TIMING · 6-FACTOR SCORE</div>
  </div>
  <div class="hmeta">
    <div>Source <b>Binance Futures</b> · Live</div>
    <div>Snapshot <b>{stamp}</b></div>
    <div>Universe <b>{n} perpetual pairs</b></div>
  </div>
</header>

<div class="sum">
  <div class="scard"><div class="k">1H Bullish</div><div class="v g">{hb}</div><div class="d">{hb/n*100:.0f}% of pairs</div></div>
  <div class="scard"><div class="k">1H Bearish</div><div class="v r">{hr}</div><div class="d">{hr/n*100:.0f}% of pairs</div></div>
  <div class="scard"><div class="k">1H Sideways</div><div class="v y">{hs}</div><div class="d">{hs/n*100:.0f}% of pairs</div></div>
  <div class="scard"><div class="k">15M Bull</div><div class="v g">{lb}</div><div class="d">{lb/n*100:.0f}% of pairs</div></div>
  <div class="scard"><div class="k">15M Bear</div><div class="v r">{lr}</div><div class="d">{lr/n*100:.0f}% of pairs</div></div>
  <div class="scard"><div class="k">Aligned Long</div><div class="v g">{al}</div><div class="d">1H + 15M</div></div>
  <div class="scard"><div class="k">Aligned Short</div><div class="v r">{as_}</div><div class="d">1H + 15M</div></div>
  <div class="scard"><div class="k">No Trade</div><div class="v y">{nt}</div><div class="d">both ranging</div></div>
  <div class="scard"><div class="k">Liquid &gt;$1M</div><div class="v" style="color:#8fc9a5">{liq}</div><div class="d">24h turnover</div></div>
</div>

<div class="strips">
  <div class="strip"><div class="st">▲ Strongest 1H Bullish</div><div class="mvwrap">{strip(top_bull,"bull")}</div></div>
  <div class="strip"><div class="st">▼ Strongest 1H Bearish</div><div class="mvwrap">{strip(top_bear,"bear")}</div></div>
</div>

<div class="toolbar">
  <button class="tbtn on" data-f="all">ALL {n}</button>
  <button class="tbtn" data-f="bull">1H BULLISH</button>
  <button class="tbtn" data-f="bear">1H BEARISH</button>
  <button class="tbtn" data-f="flat">1H SIDEWAYS</button>
  <button class="tbtn" data-f="alignL">ALIGNED LONG</button>
  <button class="tbtn" data-f="alignS">ALIGNED SHORT</button>
</div>
<div class="toolbar2">
  <input class="search" id="q" placeholder="search symbol…">
  <span class="lbl">MIN 24H VOL</span>
  <button class="tbtn on" data-v="0">ANY</button>
  <button class="tbtn" data-v="1000000">$1M+</button>
  <button class="tbtn" data-v="10000000">$10M+</button>
  <button class="tbtn" data-v="50000000">$50M+</button>
  <span class="lbl" style="margin-left:6px">SORT</span>
  <button class="tbtn on" data-s="score">SCORE</button>
  <button class="tbtn" data-s="vol">VOLUME</button>
  <div class="legend">
    <span><i class="sw" style="background:var(--green)"></i>Bull</span>
    <span><i class="sw" style="background:var(--red)"></i>Bear</span>
    <span><i class="sw" style="background:var(--amber)"></i>Sideways</span>
  </div>
</div>

<div id="grid">
{"".join(card(r, i) for i, r in enumerate(ROWS))}
<div id="empty" class="hidden">No pairs match this filter.</div>
</div>

<footer>
<b>Universe.</b> Every USDT-margined <b>perpetual</b> contract listed on Binance Futures with status TRADING — {n} pairs, 1H and 15M candles, 500 bars each.<br>
<b>Score.</b> Six weighted factors (EMA stack 24%, ADX/DMI 20%, EMA20 slope 16%, Supertrend 16%, MACD hist 14%, price structure 10%) → normalised −100 to +100. Above <b>+22</b> BULLISH, below <b>−22</b> BEARISH, between SIDEWAYS.<br>
<b>Regime veto.</b> Forced to SIDEWAYS when Choppiness &gt; 61.8 or ADX &lt; 18, regardless of score — the market is not trending (marked <b>VETO</b>).<br>
<b>Confluence.</b> 1H sets bias, 15M sets entry timing. Only full agreement counts as an aligned signal.<br>
<b>Liquidity warning.</b> Median 24h turnover across this universe is only ~$2.3M. The <b>MIN 24H VOL</b> filter defaults to ANY, so thin micro-caps appear alongside majors — use $10M+ or $50M+ before treating any signal as tradable. Slippage and wick-out risk are severe below $1M. Not financial advice.
</footer>

<script>
const grid = document.getElementById('grid');
const cards = [...document.querySelectorAll('.card')];
let F='all', VOL=0, SORT='score', Q='';

function apply(){{
  let shown=0;
  cards.forEach(c=>{{
    const h=c.dataset.h, l=c.dataset.l, v=+c.dataset.vol, s=c.dataset.sym;
    let ok=true;
    if(F==='bull') ok = h==='BULLISH';
    else if(F==='bear') ok = h==='BEARISH';
    else if(F==='flat') ok = h==='SIDEWAYS';
    else if(F==='alignL') ok = h==='BULLISH' && l==='BULLISH';
    else if(F==='alignS') ok = h==='BEARISH' && l==='BEARISH';
    if(ok && VOL>0) ok = v>=VOL;
    if(ok && Q) ok = s.includes(Q);
    c.classList.toggle('hidden',!ok);
    if(ok) shown++;
  }});
  document.getElementById('empty').classList.toggle('hidden', shown>0);
  grid.dataset.shown=shown;
}}

// sorting: reorder DOM
function sortCards(){{
  const arr=[...cards];
  arr.sort((a,b)=> SORT==='vol'
    ? (+b.dataset.vol)-(+a.dataset.vol)
    : (+b.dataset.score)-(+a.dataset.score));
  arr.forEach(c=>grid.appendChild(c));
}}

document.querySelectorAll('.toolbar .tbtn').forEach(b=>b.addEventListener('click',()=>{{
  document.querySelectorAll('.toolbar .tbtn').forEach(x=>x.classList.remove('on'));
  b.classList.add('on'); F=b.dataset.f; apply();
}}));
document.querySelectorAll('[data-v]').forEach(b=>b.addEventListener('click',()=>{{
  document.querySelectorAll('[data-v]').forEach(x=>x.classList.remove('on'));
  b.classList.add('on'); VOL=+b.dataset.v; apply();
}}));
document.querySelectorAll('[data-s]').forEach(b=>b.addEventListener('click',()=>{{
  document.querySelectorAll('[data-s]').forEach(x=>x.classList.remove('on'));
  b.classList.add('on'); SORT=b.dataset.s; sortCards(); apply();
}}));
document.getElementById('q').addEventListener('input',e=>{{ Q=e.target.value.toLowerCase().trim(); apply(); }});
sortCards(); apply();
</script>
</body></html>'''

open("/workspace/crypto_trend_filter_all.html","w").write(html)
print("written", len(html), "cards", len(ROWS))
