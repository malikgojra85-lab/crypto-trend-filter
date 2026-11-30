import json, sys, datetime, os
from collections import Counter

MINVOL = float(sys.argv[1]) if len(sys.argv) > 1 else 10_000_000
ACCOUNT = float(sys.argv[2]) if len(sys.argv) > 2 else 10_000.0

# The scan itself lives in build_signals_tracked.py (it also maintains the
# signal ledger). This script only RENDERS the JSON it produced, so the
# desktop and mobile dashboards always show the same tracked data.
SRC = "/workspace/.codebuddy/signals.json"
if not os.path.exists(SRC):
    print("no scan found — run: python3 build_signals_tracked.py", file=sys.stderr)
    sys.exit(1)
rows = json.load(open(SRC))
print(f"rendering {len(rows)} rows from {SRC}")

now = datetime.datetime.now(datetime.timezone.utc)
stamp = now.strftime("%Y-%m-%d %H:%M UTC")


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
    if q >= 1000: return f"{q:,.0f}"
    if q >= 1: return f"{q:,.2f}"
    return f"{q:.4f}"


def signal_card(d):
    sym = d["symbol"].replace("USDT", "")
    side = d["side"]
    st = d["state"]
    tone = "long" if side == "LONG" else "short"
    g = d["grade"] or "—"
    is_live = st == "TRIGGERED"

    # Lifecycle status from the ledger — a signal that already resolved must
    # not be presented as an open opportunity.
    status = (d.get("ledger_status") or "").strip()
    is_closed = bool(d.get("closed")) or status in ("STOPPED","TARGET","TP1","TP2","EXPIRED")
    pnl_r = d.get("pnl_r", d.get("ledger_pnl_r", 0.0)) or 0.0
    exit_px = d.get("exit_price", d.get("ledger_exit", 0.0)) or 0.0
    bars_held = d.get("bars_held", d.get("ledger_bars", 0)) or 0
    if status == "STOPPED":
        status_txt, status_tone = "STOPPED", "bad"
    elif status in ("TARGET","TP1","TP2"):
        status_txt, status_tone = status, "good"
    elif status == "EXPIRED":
        status_txt, status_tone = "EXPIRED", "flat"
    elif is_closed:
        status_txt, status_tone = "CLOSED", "flat"
    else:
        status_txt, status_tone = ("● LIVE" if is_live else "○ ARMED"), ("live" if is_live else "flat")

    # progress of price toward target 1
    prog = 0.0
    if (is_live or is_closed) and d["targets"]:
        span = abs(d["targets"][0] - d["entry"])
        if span > 0:
            moved = (d["price"] - d["entry"]) if side == "LONG" else (d["entry"] - d["price"])
            prog = max(0.0, min(1.0, moved / span))

    r_lines = "".join(f'<li>{r}</li>' for r in d["reasons"])
    w_lines = "".join(f'<li>{r}</li>' for r in d["warnings"])

    if is_closed:
        rclass = "good" if pnl_r > 0 else ("bad" if pnl_r < 0 else "flat")
        levels = f'''
        <div class="outcome">
          <div class="oc"><span class="ocl">RESULT</span><span class="ocv {status_tone}">{status_txt}</span></div>
          <div class="oc"><span class="ocl">PNL</span><span class="ocv {rclass}">{pnl_r:+.1f}R</span></div>
          <div class="oc"><span class="ocl">EXIT</span><span class="ocv">{fmt_px(exit_px) if exit_px else "—"}</span></div>
          <div class="oc"><span class="ocl">HELD</span><span class="ocv">{bars_held}b</span></div>
        </div>
        <div class="levels">
          <div class="lv entry"><span class="lk">ENTRY</span><span class="lvv">{fmt_px(d["entry"])}</span></div>
          <div class="lv stop"><span class="lk">STOP</span><span class="lvv">{fmt_px(d["stop"])}</span></div>
          <div class="lv tp"><span class="lk">TP1</span><span class="lvv">{fmt_px(d["targets"][0])}</span></div>
        </div>'''
    elif is_live:
        levels = f'''
        <div class="levels">
          <div class="lv entry"><span class="lk">ENTRY</span><span class="lvv">{fmt_px(d["entry"])}</span></div>
          <div class="lv stop"><span class="lk">STOP</span><span class="lvv">{fmt_px(d["stop"])}</span></div>
          <div class="lv tp"><span class="lk">TP1</span><span class="lvv">{fmt_px(d["targets"][0])}</span></div>
          <div class="lv tp"><span class="lk">TP2</span><span class="lvv">{fmt_px(d["targets"][1])}</span></div>
          <div class="lv tp3"><span class="lk">TP3</span><span class="lvv">{fmt_px(d["targets"][2])}</span></div>
        </div>
        <div class="progwrap"><div class="prog"><div class="progfill {tone}" style="width:{prog*100:.0f}%"></div>
          <div class="progmark" style="left:{prog*100:.0f}%"></div></div>
          <div class="proglbl"><span>entry</span><span>TP1</span></div></div>
        <div class="sizing">
          <div class="sz"><span class="sk">SIZE</span><span class="sv">{fmt_qty(d["size_qty"])}</span></div>
          <div class="sz"><span class="sk">NOTIONAL</span><span class="sv">${d["size_notional"]:,.0f}</span></div>
          <div class="sz"><span class="sk">RISK</span><span class="sv">${d["risk_amount"]:,.0f}</span></div>
          <div class="sz"><span class="sk">R:R</span><span class="sv">1:{d["rr_final"]:.1f}</span></div>
        </div>'''
    else:
        levels = f'<div class="waiting">Waiting for 15M trigger · 1H {d["htf_state"].lower()}</div>'

    return f'''
<div class="card {tone} {'closed' if is_closed else ('live' if is_live else 'armed')}" data-side="{side}" data-state="{st}"
     data-status="{status}" data-grade="{g}" data-trig="{d['trigger']}" data-vol="{int(d['vol'])}" data-q="{d['quality']}"
     data-sym="{sym.lower()}">
  <div class="chead">
    <div class="lhs">
      <span class="sym">{sym}<span class="perp">PERP</span></span>
      <span class="sub">{fmt_px(d['price'])} <i class="vol">{fmt_vol(d['vol'])}</i></span>
    </div>
    <div class="rhs">
      <span class="grade g{g}">{g}</span>
      <span class="sidebadge {tone}">{side}</span>
    </div>
  </div>
  <div class="statebar">
    <span class="pill {status_tone}">{status_txt}</span>
    <span class="trig">{d['trigger'] if d['trigger']!='NONE' else 'awaiting trigger'}</span>
    <span class="q">Q {d['quality']:.0f}</span>
  </div>
  {levels}
  <div class="trendrow">
    <span class="tpill {'b' if d['htf_state']=='BULLISH' else 's' if d['htf_state']=='BEARISH' else 'f'}">1H {d['htf_state'][:4]} {d['htf_score']:+.0f}</span>
    <span class="tpill {'b' if d['ltf_state']=='BULLISH' else 's' if d['ltf_state']=='BEARISH' else 'f'}">15M {d['ltf_state'][:4]} {d['ltf_score']:+.0f}</span>
    <span class="tpill n">ADX {d['adx_1h']:.0f}/{d['adx_15m']:.0f}</span>
    <span class="tpill n">ATR {d['atr_pct']:.2f}%</span>
  </div>
  <details class="why"><summary>Why this signal</summary>
    <ul class="rs">{r_lines}</ul>
    {f'<div class="warnbox"><b>Warnings</b><ul class="ws">{w_lines}</ul></div>' if w_lines else ''}
  </details>
</div>'''


cnt = Counter(d["state"] for d in rows)
grades = Counter(d["grade"] for d in rows if d["grade"])
live = [d for d in rows if d["state"] == "TRIGGERED" and not d.get("closed")]
closed = [d for d in rows if d.get("closed")]
longs = [d for d in live if d["side"] == "LONG"]
shorts = [d for d in live if d["side"] == "SHORT"]
total_risk = sum(d["risk_amount"] for d in live)
c_r = sum(d.get("pnl_r") or 0 for d in closed)
c_wr = (len([d for d in closed if (d.get("pnl_r") or 0) > 0]) / len(closed) * 100) if closed else 0

html = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Signal Engine — Binance Futures</title>
<style>
:root{{--bg:#0a0c10;--panel:#11151c;--line:#222a36;--txt:#e6ecf5;--dim:#7d8899;
  --green:#22c55e;--red:#ef4444;--amber:#f59e0b;--blue:#3b82f6;--rg:12px}}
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

.sum{{max-width:1560px;margin:0 auto 16px;display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}}
.sc{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}}
.sc .k{{font-size:9px;color:var(--dim);letter-spacing:.8px;text-transform:uppercase}}
.sc .v{{font-size:22px;font-weight:600;margin-top:5px;letter-spacing:-.5px}}
.sc .d{{font-size:9px;margin-top:3px;color:var(--dim)}}
.g{{color:var(--green)}} .r{{color:var(--red)}} .y{{color:var(--amber)}}

.toolbar{{max-width:1560px;margin:0 auto 14px;display:flex;gap:7px;flex-wrap:wrap;align-items:center}}
.tb{{background:var(--panel);border:1px solid var(--line);color:var(--dim);padding:6px 12px;
  border-radius:18px;font:inherit;font-size:10.5px;cursor:pointer;transition:.15s;letter-spacing:.4px}}
.tb:hover{{color:var(--txt);border-color:#33415c}}
.tb.on{{background:#1c2533;color:var(--txt);border-color:#3b82f6;box-shadow:0 0 0 1px #3b82f655}}
.search{{background:var(--panel);border:1px solid var(--line);color:var(--txt);font:inherit;
  font-size:11px;padding:6px 12px;border-radius:18px;outline:none;width:130px}}
.search:focus{{border-color:#3b82f6}}
.legend{{margin-left:auto;font-size:9.5px;color:var(--dim);display:flex;gap:12px}}

#grid{{max-width:1560px;margin:0 auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(392px,1fr));
  gap:11px;align-items:start}}
.card{{background:linear-gradient(180deg,var(--panel) 0%,#0e1218 100%);border:1px solid var(--line);
  border-radius:var(--rg);padding:13px;transition:.18s;position:relative;overflow:hidden}}
.card:hover{{border-color:#33415c;transform:translateY(-1px)}}
.card::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:3px}}
.card.long::before{{background:var(--green)}}
.card.short::before{{background:var(--red)}}
.card.armed{{opacity:.72}}
.card.armed::before{{opacity:.45}}
.card.armed:hover{{opacity:.92}}

.chead{{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:9px}}
.lhs{{display:flex;flex-direction:column;gap:2px;min-width:0}}
.sym{{font-size:14px;font-weight:600;display:flex;align-items:center;gap:5px}}
.perp{{font-size:7px;color:var(--dim);border:1px solid #2c3648;border-radius:3px;padding:1px 3px;font-weight:400}}
.sub{{font-size:10.5px;color:var(--dim)}}
.vol{{font-style:normal;margin-left:3px;color:#5f6b7d}}
.rhs{{display:flex;align-items:center;gap:6px}}
.grade{{width:22px;height:22px;border-radius:6px;display:flex;align-items:center;justify-content:center;
  font-size:11px;font-weight:700;border:1px solid}}
.gA{{color:#4ade80;background:#0d2a18;border-color:#22c55e}}
.gB{{color:#60a5fa;background:#0e1c2e;border-color:#3b82f6}}
.gC{{color:#fbbf24;background:#241d0b;border-color:#a16207}}
.gD{{color:#9ca3af;background:#1a1f28;border-color:#374151}}
.g—{{color:var(--dim);background:#151a22;border-color:#2a3340}}
.sidebadge{{font-size:9px;font-weight:700;padding:3px 7px;border-radius:5px;letter-spacing:.5px;border:1px solid}}
.sidebadge.long{{color:var(--green);background:#0d2a18;border-color:#1b5e35}}
.sidebadge.short{{color:var(--red);background:#2a0f0f;border-color:#7a2020}}

.statebar{{display:flex;align-items:center;gap:7px;margin-bottom:10px;font-size:9px}}
.pill{{padding:2px 7px;border-radius:4px;border:1px solid;font-weight:600;letter-spacing:.4px}}
.pill.long{{color:var(--green);background:#0d2a18;border-color:#1b5e35}}
.pill.short{{color:var(--red);background:#2a0f0f;border-color:#7a2020}}
.pill.good{{color:var(--green);background:#0d2a18;border-color:#1b5e35}}
.pill.bad{{color:var(--red);background:#2a0f0f;border-color:#7a2020}}
.pill.flat{{color:var(--dim);background:#1a1f28;border-color:#2a3340}}
.pill.live{{color:var(--green);background:#0d2a18;border-color:#1b5e35}}
.card.closed{{opacity:.92}}
.card.closed::before{{background:var(--dim)}}
.outcome{{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;margin-bottom:9px}}
.oc{{background:#0d1117;border:1px solid #1e2630;border-radius:6px;padding:5px 6px;
  display:flex;flex-direction:column;gap:1px;min-width:0}}
.ocl{{font-size:7px;color:var(--dim);letter-spacing:.6px}}
.ocv{{font-size:10.5px;font-weight:700;font-variant-numeric:tabular-nums;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.ocv.good{{color:var(--green)}} .ocv.bad{{color:var(--red)}} .ocv.flat{{color:var(--dim)}}
.trig{{color:var(--dim);letter-spacing:.3px}}
.q{{margin-left:auto;color:var(--dim);font-variant-numeric:tabular-nums}}

.levels{{display:grid;grid-template-columns:1.25fr 1.25fr 1fr 1fr 1fr;gap:4px;margin-bottom:9px}}
.lv{{background:#0d1117;border:1px solid #1e2630;border-radius:6px;padding:5px 6px;
  display:flex;flex-direction:column;gap:2px;min-width:0}}
.lk{{font-size:7px;color:var(--dim);letter-spacing:.6px}}
.lvv{{font-size:9.5px;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;letter-spacing:-.3px}}
.lv.entry{{border-color:#1e3a5f;background:#0b1622}} .lv.entry .lvv{{color:#7dd3fc}}
.lv.stop{{border-color:#5f1e1e;background:#1a0d0d}} .lv.stop .lvv{{color:#fca5a5}}
.lv.tp{{border-color:#1e4f30;background:#0a1a11}} .lv.tp .lvv{{color:#86efac}}
.lv.tp3 .lvv{{color:#4ade80;font-weight:600}}

.progwrap{{margin-bottom:10px}}
.prog{{height:4px;background:#1a1f28;border-radius:2px;position:relative;overflow:visible}}
.progfill{{height:100%;border-radius:2px;transition:.4s}}
.progfill.long{{background:linear-gradient(90deg,#166534,var(--green))}}
.progfill.short{{background:linear-gradient(90deg,#7f1d1d,var(--red))}}
.progmark{{position:absolute;top:-3px;width:2px;height:10px;background:#e6ecf5;border-radius:1px}}
.proglbl{{display:flex;justify-content:space-between;font-size:7.5px;color:var(--dim);margin-top:3px}}

.sizing{{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;padding:8px;background:#0b0f14;
  border:1px solid #1a212b;border-radius:7px;margin-bottom:10px}}
.sz{{display:flex;flex-direction:column;gap:2px;min-width:0}}
.sk{{font-size:7px;color:var(--dim);letter-spacing:.5px}}
.sv{{font-size:10px;color:#c3ccd9;font-variant-numeric:tabular-nums;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}}

.waiting{{background:#0d1117;border:1px dashed #253040;border-radius:7px;padding:12px;
  text-align:center;font-size:10px;color:var(--dim);margin-bottom:10px}}

.trendrow{{display:flex;gap:5px;flex-wrap:wrap}}
.tpill{{font-size:8.5px;padding:2px 6px;border-radius:4px;border:1px solid;letter-spacing:.2px;
  font-variant-numeric:tabular-nums}}
.tpill.b{{color:var(--green);background:#0b2417;border-color:#1b5e35}}
.tpill.s{{color:var(--red);background:#28100f;border-color:#7a2020}}
.tpill.f{{color:var(--amber);background:#1a1a14;border-color:#4d4420}}
.tpill.n{{color:var(--dim);background:#151a22;border-color:#2a3340}}

.why{{margin-top:9px;border-top:1px solid var(--line);padding-top:8px}}
.why summary{{font-size:9.5px;color:var(--dim);cursor:pointer;list-style:none;display:flex;
  align-items:center;gap:4px;user-select:none}}
.why summary::-webkit-details-marker{{display:none}}
.why summary::before{{content:"▸";font-size:8px;transition:.15s}}
.why[open] summary::before{{transform:rotate(90deg)}}
.why summary:hover{{color:var(--txt)}}
.rs,.ws{{list-style:none;margin-top:6px;display:flex;flex-direction:column;gap:3px}}
.rs li,.ws li{{font-size:9px;color:#a8b3c2;line-height:1.45;padding-left:9px;position:relative}}
.rs li::before{{content:"·";position:absolute;left:2px;color:var(--dim)}}
.ws li::before{{content:"!";position:absolute;left:2px;color:var(--amber);font-weight:700;font-size:8px}}
.warnbox{{margin-top:7px;background:#1a1608;border:1px solid #3d3410;border-radius:5px;padding:6px 8px}}
.warnbox b{{font-size:8px;color:var(--amber);letter-spacing:.6px;display:block;margin-bottom:3px}}
.ws li{{color:#d4b96a}}

#empty{{grid-column:1/-1;text-align:center;padding:50px;color:var(--dim);font-size:12px}}
footer{{max-width:1560px;margin:26px auto 0;padding-top:14px;border-top:1px solid var(--line);
  font-size:10px;color:var(--dim);line-height:1.8}}
footer b{{color:#9aa6b6}}
.hidden{{display:none!important}}
@media(max-width:700px){{body{{padding:14px 10px 40px}}#grid{{grid-template-columns:1fr}}
  .levels{{grid-template-columns:repeat(3,1fr)}}.sizing{{grid-template-columns:1fr 1fr}}}}
</style></head>
<body>

<header>
  <div>
    <h1><span class="dot"></span>Signal Engine</h1>
    <div class="sub">ENTRY · STOP · TARGETS · POSITION SIZE — BUILT ON THE TREND FILTER</div>
  </div>
  <div class="hmeta">
    <div>Source <b>Binance Futures</b> · Live</div>
    <div>Snapshot <b>{stamp}</b></div>
    <div>Universe <b>{len(rows)} pairs</b> · min vol <b>${MINVOL/1e6:.0f}M</b></div>
    <div>Account <b>${ACCOUNT:,.0f}</b> · risk <b>1%/trade</b></div>
  </div>
</header>

<div class="sum">
  <div class="sc"><div class="k">Live Signals</div><div class="v g">{len(live)}</div><div class="d">15M triggered</div></div>
  <div class="sc"><div class="k">Long</div><div class="v g">{len(longs)}</div><div class="d">buy entries</div></div>
  <div class="sc"><div class="k">Short</div><div class="v r">{len(shorts)}</div><div class="d">sell entries</div></div>
  <div class="sc"><div class="k">Armed</div><div class="v y">{cnt['ARMED']}</div><div class="d">awaiting trigger</div></div>
  <div class="sc"><div class="k">A / B Grade</div><div class="v">{grades['A']} / {grades['B']}</div><div class="d">highest quality</div></div>
  <div class="sc"><div class="k">Total Risk</div><div class="v">${total_risk:,.0f}</div><div class="d">if all live hit stops</div></div>
  <div class="sc"><div class="k">Closed</div><div class="v">{len(closed)}</div><div class="d">{c_r:+.1f}R · {c_wr:.0f}% win</div></div>
</div>

<div class="toolbar">
  <button class="tb on" data-f="live">LIVE {len(live)}</button>
  <button class="tb" data-f="all">ALL {len(rows)}</button>
  <button class="tb" data-f="long">LONG</button>
  <button class="tb" data-f="short">SHORT</button>
  <button class="tb" data-f="A">GRADE A</button>
  <button class="tb" data-f="AB">A + B</button>
  <button class="tb" data-f="breakout">BREAKOUT</button>
  <button class="tb" data-f="pullback">PULLBACK</button>
  <button class="tb" data-f="closed">CLOSED {len(closed)}</button>
  <input class="search" id="q" placeholder="search…">
  <div class="legend"><span>Q = quality 0-100</span></div>
</div>

<div id="grid">
{"".join(signal_card(d) for d in rows)}
<div id="empty" class="hidden">No signals match this filter.</div>
</div>

<footer>
<b>How a signal is built.</b> The 1H trend filter must show BULLISH or BEARISH — SIDEWAYS or vetoed pairs never produce signals. If 1H and 15M directly conflict (1H bull + 15M bear, or the reverse) the pair is skipped rather than traded counter-trend.<br>
<b>Triggers (15M).</b> <b>PULLBACK</b> — price closed below EMA20 within the last 6 bars and has now reclaimed it. <b>BREAKOUT</b> — price closed beyond the prior 20-bar high/low. <b>RECLAIM</b> — price regained or lost EMA50. No trigger means the pair is ARMED, not tradeable yet.<br>
<b>Risk model.</b> Stop = entry ∓ 1.5 × ATR(14) on the 15M, so distance scales with each coin's volatility. Targets sit at 1R, 2R and 3R. Position size = (account × 1%) ÷ stop distance, which caps loss at 1% per trade regardless of the coin's price.<br>
<b>Grade.</b> Blends 1H score (40), 1H ADX (20), 15M score (25) and payoff (15), then penalises chop and wide stops. A stop wider than 4% of price is capped at grade C — a setup you cannot size tightly is not a good setup.<br>
<b>Read this before trading.</b> These are mechanical readings of price structure at a single moment, not predictions, and they do not account for funding, news, or correlation. Several live signals can be the same macro move across correlated alts — treat total risk as portfolio risk, not per-card risk. Not financial advice.
</footer>

<script>
const grid=document.getElementById('grid');
const cards=[...document.querySelectorAll('.card')];
let F='live', Q='';
function apply(){{
  let n=0;
  cards.forEach(c=>{{
    const st=c.dataset.state, side=c.dataset.side, g=c.dataset.grade,
          tr=(c.dataset.trig||'').toLowerCase(), sym=c.dataset.sym,
          cl=c.classList.contains('closed');
    let ok=true;
    if(F==='live') ok = st==='TRIGGERED' && !cl;
    else if(F==='closed') ok = cl;
    else if(F==='long') ok = st==='TRIGGERED' && !cl && side==='LONG';
    else if(F==='short') ok = st==='TRIGGERED' && !cl && side==='SHORT';
    else if(F==='A') ok = st==='TRIGGERED' && !cl && g==='A';
    else if(F==='AB') ok = st==='TRIGGERED' && !cl && (g==='A'||g==='B');
    else if(F==='breakout') ok = st==='TRIGGERED' && !cl && tr==='breakout';
    else if(F==='pullback') ok = st==='TRIGGERED' && !cl && tr==='pullback';
    if(ok && Q) ok = sym.includes(Q);
    c.classList.toggle('hidden',!ok); if(ok) n++;
  }});
  document.getElementById('empty').classList.toggle('hidden', n>0);
}}
document.querySelectorAll('.tb').forEach(b=>b.addEventListener('click',()=>{{
  document.querySelectorAll('.tb').forEach(x=>x.classList.remove('on'));
  b.classList.add('on'); F=b.dataset.f; apply();
}}));
document.getElementById('q').addEventListener('input',e=>{{Q=e.target.value.toLowerCase().trim();apply();}});
apply();
</script>
</body></html>'''

open("/workspace/signal_engine_dashboard.html", "w").write(html)
print("written", len(html))
