"""
Render a mobile-first signal dashboard from the scan JSON.

  python3 build_signals_mobile.py            # reads .codebuddy/signals.json
  python3 build_signals_mobile.py <json> <out.html>
"""
import json, sys, datetime
from collections import Counter

SRC = sys.argv[1] if len(sys.argv) > 1 else "/workspace/.codebuddy/signals.json"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/workspace/signals_mobile.html"

rows = json.load(open(SRC))
now = datetime.datetime.now(datetime.timezone.utc)
stamp = now.strftime("%b %d · %H:%M UTC")


def fmt_px(p):
    if p >= 1000: return f"{p:,.2f}"
    if p >= 1: return f"{p:,.4f}"
    if p >= 0.01: return f"{p:.5f}"
    return f"{p:.7f}"


def fmt_vol(v):
    if v >= 1e9: return f"${v/1e9:.1f}B"
    if v >= 1e6: return f"${v/1e6:.1f}M"
    return f"${v/1e3:.0f}K"


def fmt_qty(q):
    if q >= 100000: return f"{q:,.0f}"
    if q >= 1000: return f"{q:,.1f}"
    if q >= 1: return f"{q:,.2f}"
    return f"{q:.4f}"


live = [d for d in rows if d["state"] == "TRIGGERED"]
armed = [d for d in rows if d["state"] == "ARMED"]
longs = [d for d in live if d["side"] == "LONG"]
shorts = [d for d in live if d["side"] == "SHORT"]
total_risk = sum(d["risk_amount"] for d in live)
grades = Counter(d["grade"] for d in live if d["grade"])
best = max(live, key=lambda d: d["quality"]) if live else None


def card(d):
    sym = d["symbol"].replace("USDT", "")
    side = d["side"]
    tone = "long" if side == "LONG" else "short"
    is_live = d["state"] == "TRIGGERED"
    g = d["grade"] or "-"

    prog = 0.0
    if is_live and d["targets"]:
        span = abs(d["targets"][0] - d["entry"])
        if span > 0:
            moved = (d["price"] - d["entry"]) if side == "LONG" else (d["entry"] - d["price"])
            prog = max(0.0, min(1.0, moved / span))

    # price distance to stop / tp1, useful on a phone
    stop_dist = abs(d["price"] - d["stop"]) / d["price"] * 100
    tp1_dist = abs(d["targets"][0] - d["price"]) / d["price"] * 100 if d["targets"] else 0

    reasons = "".join(f"<li>{r}</li>" for r in d["reasons"])
    warns = "".join(f"<li>{r}</li>" for r in d["warnings"])

    if is_live:
        body = f'''
    <div class="levels">
      <div class="lv stop"><span class="lk">STOP</span><span class="lvv">{fmt_px(d["stop"])}</span><span class="ld">-{stop_dist:.1f}%</span></div>
      <div class="lv entry"><span class="lk">ENTRY</span><span class="lvv">{fmt_px(d["entry"])}</span><span class="ld">now {fmt_px(d["price"])}</span></div>
      <div class="lv tp"><span class="lk">TP1</span><span class="lvv">{fmt_px(d["targets"][0])}</span><span class="ld">+{tp1_dist:.1f}%</span></div>
    </div>
    <div class="progwrap">
      <div class="prog"><div class="progfill {tone}" style="width:{prog*100:.1f}%"></div>
        <div class="progmark" style="left:{prog*100:.1f}%"></div></div>
      <div class="proglbl"><span>entry</span><span>{prog*100:.0f}% to TP1</span><span>TP1</span></div>
    </div>
    <div class="tp234">
      <span><b>TP2</b> {fmt_px(d["targets"][1])}</span>
      <span><b>TP3</b> {fmt_px(d["targets"][2])}</span>
      <span class="rr">R:R <b>1:{d["rr_final"]:.1f}</b></span>
    </div>
    <div class="sizing">
      <div class="sz"><span class="sk">SIZE</span><span class="sv">{fmt_qty(d["size_qty"])}</span></div>
      <div class="sz"><span class="sk">NOTIONAL</span><span class="sv">${d["size_notional"]:,.0f}</span></div>
      <div class="sz"><span class="sk">RISK</span><span class="sv risk">${d["risk_amount"]:,.0f}</span></div>
      <div class="sz"><span class="sk">STOP DIST</span><span class="sv">{d["risk_pct"]:.2f}%</span></div>
    </div>'''
    else:
        body = f'''
    <div class="waiting"><span class="wdot"></span>Waiting for 15M trigger · 1H {d["htf_state"].lower()}, 15M {d["ltf_state"].lower()}</div>
    <div class="tp234"><span>1H {d["htf_score"]:+.0f}</span><span>15M {d["ltf_score"]:+.0f}</span><span>ADX {d["adx_1h"]:.0f}</span></div>'''

    return f'''
<article class="card {tone} {'live' if is_live else 'armed'}" data-side="{side}" data-state="{d["state"]}"
  data-grade="{g}" data-trig="{d["trigger"]}" data-sym="{sym.lower()}" data-q="{d["quality"]}" data-vol="{int(d["vol"])}">
  <div class="chead">
    <div class="lhs">
      <h2 class="sym">{sym}</h2>
      <span class="meta">{fmt_px(d["price"])} · {fmt_vol(d["vol"])}</span>
    </div>
    <div class="rhs">
      <span class="grade g{g}">{g}</span>
      <span class="side {tone}">{"▲" if side == "LONG" else "▼"} {side}</span>
    </div>
  </div>
  <div class="statebar">
    <span class="stpill {tone}">{"● LIVE" if is_live else "○ ARMED"}</span>
    <span class="trig">{d["trigger"] if d["trigger"] != "NONE" else "no trigger"}</span>
    <span class="q">Q {d["quality"]:.0f}</span>
  </div>
  {body}
  <div class="trendrow">
    <span class="tp {"b" if d["htf_state"]=="BULLISH" else "s" if d["htf_state"]=="BEARISH" else "f"}">1H {d["htf_state"][:4]} {d["htf_score"]:+.0f}</span>
    <span class="tp {"b" if d["ltf_state"]=="BULLISH" else "s" if d["ltf_state"]=="BEARISH" else "f"}">15M {d["ltf_state"][:4]} {d["ltf_score"]:+.0f}</span>
    <span class="tp n">ADX {d["adx_1h"]:.0f}/{d["adx_15m"]:.0f}</span>
    <span class="tp n">ATR {d["atr_pct"]:.2f}%</span>
  </div>
  <details class="why"><summary>Why this signal</summary>
    <ul class="rs">{reasons}</ul>
    {f'<div class="warnbox"><b>WARNINGS</b><ul class="ws">{warns}</ul></div>' if warns else ''}
  </details>
</article>'''


html = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0a0c10">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<title>Signals</title>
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

/* ---------- header ---------- */
.top{{position:sticky;top:0;z-index:30;background:rgba(10,12,16,.94);
  backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
  border-bottom:1px solid var(--line);padding:calc(10px + env(safe-area-inset-top,0px)) 16px 10px}}
.thead{{display:flex;align-items:center;gap:9px}}
.dot{{width:7px;height:7px;border-radius:50%;background:var(--green);flex:none;
  box-shadow:0 0 0 0 rgba(34,197,94,.6);animation:pulse 2s infinite}}
@keyframes pulse{{70%{{box-shadow:0 0 0 8px rgba(34,197,94,0)}}100%{{box-shadow:0 0 0 0 rgba(34,197,94,0)}}}}
h1{{font-size:16px;font-weight:600;letter-spacing:-.2px}}
.tstamp{{margin-left:auto;font-size:11px;color:var(--dim);font-variant-numeric:tabular-nums}}

/* hero stats */
.hero{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:11px}}
.hs{{background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:9px 10px}}
.hs .k{{font-size:9px;color:var(--dim);letter-spacing:.7px;text-transform:uppercase}}
.hs .v{{font-size:20px;font-weight:600;letter-spacing:-.6px;margin-top:2px;
  font-variant-numeric:tabular-nums}}
.hs .d{{font-size:9.5px;color:var(--dim);margin-top:1px}}
.g{{color:var(--green)}} .r{{color:var(--red)}} .y{{color:var(--amber)}}
.hs.risk{{grid-column:span 3;display:flex;align-items:center;gap:12px;padding:10px 12px}}
.hs.risk .k{{flex:none;writing-mode:vertical-rl;transform:rotate(180deg);
  letter-spacing:.6px;font-size:8.5px;text-align:center}}
.hs.risk .v{{margin:0;font-size:18px;flex:none}}
.hs.risk .d{{margin:0;margin-left:auto;text-align:right;max-width:58%;line-height:1.35}}

/* ---------- filter rails ---------- */
.railwrap{{position:relative;-webkit-mask-image:linear-gradient(90deg,#000 0,#000 88%,transparent 100%);
  mask-image:linear-gradient(90deg,#000 0,#000 88%,transparent 100%)}}
.rail{{display:flex;gap:7px;overflow-x:auto;scrollbar-width:none;
  padding:9px 16px 0;margin:0 -16px;
  scroll-snap-type:x proximity;-webkit-overflow-scrolling:touch}}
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

/* ---------- list ---------- */
#list{{padding:12px 12px 0;display:flex;flex-direction:column;gap:11px}}
.card{{background:linear-gradient(180deg,#11151c 0%,#0d1015 100%);
  border:1px solid var(--line);border-radius:var(--r);padding:13px 13px 12px;
  position:relative;overflow:hidden}}
.card::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:3px}}
.card.long::before{{background:var(--green)}}
.card.short::before{{background:var(--red)}}
.card.armed{{opacity:.74}}
.card.armed::before{{opacity:.45}}

.chead{{display:flex;align-items:flex-start;gap:8px;margin-bottom:9px}}
.lhs{{min-width:0;flex:1}}
.sym{{font-size:17px;font-weight:700;letter-spacing:-.3px;line-height:1.15}}
.meta{{font-size:11px;color:var(--dim);font-variant-numeric:tabular-nums;display:block;margin-top:2px}}
.rhs{{display:flex;align-items:center;gap:7px;flex:none}}
.grade{{width:26px;height:26px;border-radius:7px;display:flex;align-items:center;justify-content:center;
  font-size:13px;font-weight:700;border:1px solid;flex:none}}
.gA{{color:#4ade80;background:#0d2a18;border-color:#22c55e}}
.gB{{color:#60a5fa;background:#0e1c2e;border-color:#3b82f6}}
.gC{{color:#fbbf24;background:#241d0b;border-color:#a16207}}
.gD{{color:#9ca3af;background:#1a1f28;border-color:#374151}}
.g-{{color:var(--dim);background:#151a22;border-color:#2a3340}}
.side{{font-size:11px;font-weight:700;padding:5px 9px;border-radius:6px;
  letter-spacing:.4px;border:1px solid;white-space:nowrap}}
.side.long{{color:var(--green);background:#0d2a18;border-color:#1b5e35}}
.side.short{{color:var(--red);background:#2a0f0f;border-color:#7a2020}}

.statebar{{display:flex;align-items:center;gap:8px;margin-bottom:11px;font-size:10.5px}}
.stpill{{padding:3px 8px;border-radius:5px;border:1px solid;font-weight:700;letter-spacing:.3px}}
.stpill.long{{color:var(--green);background:#0d2a18;border-color:#1b5e35}}
.stpill.short{{color:var(--red);background:#2a0f0f;border-color:#7a2020}}
.trig{{color:var(--dim);letter-spacing:.3px}}
.q{{margin-left:auto;color:var(--dim);font-variant-numeric:tabular-nums}}

/* the three numbers that matter: big and thumb-readable */
.levels{{display:grid;grid-template-columns:1fr 1.15fr 1fr;gap:6px;margin-bottom:10px}}
.lv{{background:#0d1117;border:1px solid #1e2630;border-radius:8px;padding:7px 8px;
  display:flex;flex-direction:column;gap:1px;min-width:0}}
.lk{{font-size:8.5px;color:var(--dim);letter-spacing:.7px}}
.lvv{{font-size:13px;font-variant-numeric:tabular-nums;font-weight:600;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;letter-spacing:-.4px}}
.ld{{font-size:9px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.lv.entry{{border-color:#1e3a5f;background:#0b1622}} .lv.entry .lvv{{color:#7dd3fc;font-size:14px}}
.lv.stop{{border-color:#5f1e1e;background:#1a0d0d}} .lv.stop .lvv{{color:#fca5a5}}
.lv.stop .ld{{color:#c97070}}
.lv.tp{{border-color:#1e4f30;background:#0a1a11}} .lv.tp .lvv{{color:#86efac}}
.lv.tp .ld{{color:#6fae86}}

.progwrap{{margin-bottom:10px}}
.prog{{height:5px;background:#1a1f28;border-radius:3px;position:relative}}
.progfill{{height:100%;border-radius:3px}}
.progfill.long{{background:linear-gradient(90deg,#166534,var(--green))}}
.progfill.short{{background:linear-gradient(90deg,#7f1d1d,var(--red))}}
.progmark{{position:absolute;top:-4px;width:2px;height:13px;background:#e6ecf5;border-radius:1px}}
.proglbl{{display:flex;justify-content:space-between;font-size:9px;color:var(--dim);margin-top:4px}}
.proglbl span:nth-child(2){{color:#b8c2d0}}

.tp234{{display:flex;gap:12px;flex-wrap:wrap;font-size:10.5px;color:#a8b3c2;
  font-variant-numeric:tabular-nums;margin-bottom:10px}}
.tp234 b{{color:var(--dim);font-weight:400;font-size:9px;letter-spacing:.4px;margin-right:3px}}
.tp234 .rr{{margin-left:auto;color:var(--dim)}}
.tp234 .rr b{{color:#93c5fd;font-size:11px;font-weight:600;letter-spacing:0}}

.sizing{{display:grid;grid-template-columns:repeat(2,1fr);gap:6px;padding:9px;
  background:#0b0f14;border:1px solid #1a212b;border-radius:9px;margin-bottom:10px}}
.sz{{display:flex;flex-direction:column;gap:1px;min-width:0}}
.sk{{font-size:8.5px;color:var(--dim);letter-spacing:.5px}}
.sv{{font-size:12.5px;color:#c3ccd9;font-variant-numeric:tabular-nums;font-weight:500;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.sv.risk{{color:#fbbf24}}

.waiting{{display:flex;align-items:center;gap:8px;background:#0d1117;
  border:1px dashed #253040;border-radius:9px;padding:11px 12px;
  font-size:11.5px;color:var(--dim);margin-bottom:9px;line-height:1.35}}
.wdot{{width:6px;height:6px;border-radius:50%;background:var(--amber);flex:none;
  animation:blink 1.6s infinite}}
@keyframes blink{{50%{{opacity:.25}}}}

.trendrow{{display:flex;gap:5px;flex-wrap:wrap}}
.tp{{font-size:9.5px;padding:3px 7px;border-radius:5px;border:1px solid;letter-spacing:.2px;
  font-variant-numeric:tabular-nums}}
.tp.b{{color:var(--green);background:#0b2417;border-color:#1b5e35}}
.tp.s{{color:var(--red);background:#28100f;border-color:#7a2020}}
.tp.f{{color:var(--amber);background:#1a1a14;border-color:#4d4420}}
.tp.n{{color:var(--dim);background:#151a22;border-color:#2a3340}}

.why{{margin-top:10px;border-top:1px solid var(--line);padding-top:9px}}
.why summary{{font-size:11.5px;color:var(--dim);cursor:pointer;list-style:none;
  display:flex;align-items:center;gap:5px;user-select:none;min-height:24px}}
.why summary::-webkit-details-marker{{display:none}}
.why summary::before{{content:"▸";font-size:9px;transition:.15s}}
.why[open] summary::before{{transform:rotate(90deg)}}
.rs,.ws{{list-style:none;margin-top:7px;display:flex;flex-direction:column;gap:5px}}
.rs li,.ws li{{font-size:11.5px;color:#a8b3c2;line-height:1.45;padding-left:10px;position:relative}}
.rs li::before{{content:"·";position:absolute;left:2px;color:var(--dim)}}
.ws li::before{{content:"!";position:absolute;left:2px;color:var(--amber);font-weight:700}}
.warnbox{{margin-top:9px;background:#1a1608;border:1px solid #3d3410;border-radius:7px;padding:8px 10px}}
.warnbox b{{font-size:9px;color:var(--amber);letter-spacing:.7px;display:block;margin-bottom:4px}}
.ws li{{color:#d4b96a}}

#empty{{text-align:center;padding:60px 20px;color:var(--dim);font-size:13px;line-height:1.6}}
footer{{padding:22px 16px 10px;font-size:11px;color:#5f6b7d;line-height:1.65}}
footer b{{color:#8b97a8}}
.hidden{{display:none!important}}

/* ---------- bottom tab bar ---------- */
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
  .hs.risk{{grid-column:span 6}}
}}
@media(prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style></head>
<body>

<header class="top">
  <div class="thead">
    <span class="dot"></span>
    <h1>Signals</h1>
    <span class="tstamp">{stamp}</span>
  </div>

  <div class="hero">
    <div class="hs"><div class="k">Live</div><div class="v g">{len(live)}</div><div class="d">triggered</div></div>
    <div class="hs"><div class="k">Long</div><div class="v g">{len(longs)}</div><div class="d">▲ buy</div></div>
    <div class="hs"><div class="k">Short</div><div class="v r">{len(shorts)}</div><div class="d">▼ sell</div></div>
    <div class="hs risk">
      <div class="k">TOTAL RISK</div>
      <div class="v y">${total_risk:,.0f}</div>
      <div class="d">if every live signal hits its stop · {grades["A"]}× A-grade setups</div>
    </div>
  </div>

  <div class="railwrap">
    <div class="rail" id="rail1">
      <button class="chip on" data-f="live">LIVE <span class="n">{len(live)}</span></button>
      <button class="chip" data-f="all">ALL <span class="n">{len(rows)}</span></button>
      <button class="chip" data-f="A">GRADE A <span class="n">{len([d for d in live if d["grade"]=="A"])}</span></button>
      <button class="chip" data-f="AB">A + B <span class="n">{len([d for d in live if d["grade"] in ("A","B")])}</span></button>
      <button class="chip" data-f="breakout">BREAKOUT</button>
      <button class="chip" data-f="pullback">PULLBACK</button>
      <button class="chip" data-f="reclaim">RECLAIM</button>
      <button class="chip" data-f="armed">ARMED <span class="n">{len(armed)}</span></button>
    </div>
  </div>

  <div class="searchrow">
    <input class="search" id="q" type="search" inputmode="search"
      placeholder="Search symbol…" autocomplete="off" autocorrect="off" spellcheck="false">
  </div>
</header>

<main id="list">
{"".join(card(d) for d in rows)}
<div id="empty" class="hidden">No signals match this filter.<br><span style="font-size:11px">Try LIVE or ALL.</span></div>
</main>

<footer>
<b>How a signal is built.</b> The 1H filter must be BULLISH or BEARISH — sideways or vetoed pairs never produce a signal, and a direct 1H/15M conflict is skipped rather than traded counter-trend.<br>
<b>Triggers (15M).</b> PULLBACK = price dipped below EMA20 and reclaimed it. BREAKOUT = close beyond the prior 20-bar high/low. RECLAIM = price regained or lost EMA50. No trigger means ARMED, not tradeable.<br>
<b>Risk.</b> Stop = entry ∓ 1.5 × ATR(14) on the 15M. Targets at 1R / 2R / 3R. Size is solved so a stop-out costs exactly 1% of the account, whatever the coin's price or volatility.<br>
<b>Grade.</b> 1H score (40) + 1H ADX (20) + 15M score (25) + payoff (15), penalised for chop and wide stops. A stop wider than 4% of price is capped at C.<br>
<b>Read this first.</b> Mechanical readings of price structure at one moment — not predictions. No funding, news or correlation adjustment. Several live signals are often the same macro move across correlated alts, so <b>total risk</b> is the portfolio number that matters. Not financial advice.
</footer>

<nav class="tabs">
  <a href="signals_mobile.html" class="on"><span class="ic">◆</span>Signals</a>
  <a href="trend_mobile.html"><span class="ic">▤</span>Trend</a>
</nav>

<script>
const list = document.getElementById('list');
const cards = [...list.querySelectorAll('.card')];
let F = 'live', Q = '';

function apply(){{
  let n = 0;
  cards.forEach(c => {{
    const st = c.dataset.state, side = c.dataset.side, g = c.dataset.grade,
          tr = (c.dataset.trig || '').toLowerCase(), sym = c.dataset.sym;
    let ok = true;
    if (F === 'live') ok = st === 'TRIGGERED';
    else if (F === 'armed') ok = st === 'ARMED';
    else if (F === 'A') ok = st === 'TRIGGERED' && g === 'A';
    else if (F === 'AB') ok = st === 'TRIGGERED' && (g === 'A' || g === 'B');
    else if (F === 'breakout') ok = st === 'TRIGGERED' && tr === 'breakout';
    else if (F === 'pullback') ok = st === 'TRIGGERED' && tr === 'pullback';
    else if (F === 'reclaim') ok = st === 'TRIGGERED' && tr === 'reclaim';
    if (ok && Q) ok = sym.includes(Q);
    c.classList.toggle('hidden', !ok);
    if (ok) n++;
  }});
  document.getElementById('empty').classList.toggle('hidden', n > 0);
}}

document.querySelectorAll('.chip').forEach(b => b.addEventListener('click', () => {{
  document.querySelectorAll('.chip').forEach(x => x.classList.remove('on'));
  b.classList.add('on');
  F = b.dataset.f;
  apply();
  window.scrollTo({{ top: 0, behavior: 'smooth' }});
}}));

const qi = document.getElementById('q');
qi.addEventListener('input', e => {{ Q = e.target.value.toLowerCase().trim(); apply(); }});

apply();
</script>
</body></html>'''

open(OUT, "w").write(html)
print(f"written {OUT} ({len(html):,} bytes) · {len(rows)} cards · {len(live)} live")
