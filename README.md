# Crypto Trend Filter Engine

Multi-timeframe trend classifier for **all Binance USDT-margined perpetual futures**.

Classifies every pair as **BULLISH / BEARISH / SIDEWAYS** on two timeframes — **1H** for
directional bias and **15M** for entry timing — using live Binance Futures data.

The universe is discovered at runtime from the exchange-info endpoint, so new listings
are picked up automatically. Current coverage: **522 USDT perpetual contracts**.

---

## How it works

Each timeframe is scored by six weighted factors, normalised to **−100 … +100**:

| Factor | Weight | What it reads |
| --- | --- | --- |
| EMA stack (20/50/200) | 24% | Alignment of the three EMAs |
| ADX / DMI | 20% | Trend strength × directional dominance |
| EMA20 slope | 16% | ATR-normalised momentum over N bars |
| Supertrend | 16% | ATR trailing-stop direction and age |
| MACD histogram | 14% | Momentum sign and magnitude |
| Price structure | 10% | Position vs EMA20 + swing high/low sequence |

**Classification**

- `score > +22` → **BULLISH**
- `score < −22` → **BEARISH**
- otherwise → **SIDEWAYS**

**Regime veto** — a pair is forced to SIDEWAYS regardless of score when the
Choppiness Index is above `61.8` or ADX is below `18`. The market is not trending,
so a directional call would be noise. These are marked `VETO` in the UI.

**Confluence** — 1H sets the bias, 15M sets the timing. Only full agreement counts
as an aligned signal; everything else is treated as a wait or a counter-trend pullback.

| 1H | 15M | Verdict |
| --- | --- | --- |
| BULLISH | BULLISH | STRONG LONG |
| BEARISH | BEARISH | STRONG SHORT |
| BULLISH | SIDEWAYS | LONG BIAS — WAIT |
| BEARISH | SIDEWAYS | SHORT BIAS — WAIT |
| SIDEWAYS | BULLISH / BEARISH | EARLY — NO HTF SUPPORT |
| BULLISH | BEARISH | PULLBACK IN UPTREND |
| BEARISH | BULLISH | BOUNCE IN DOWNTREND |
| SIDEWAYS | SIDEWAYS | NO TRADE |

---

## Signal engine

The trend filter answers *which way*. The signal engine answers *where do I get in,
where is my stop, and where do I take profit*.

A signal requires the **1H filter to confirm a trend** — SIDEWAYS or vetoed pairs
never produce signals, and a 1H/15M conflict is skipped rather than traded
counter-trend. The **15M supplies the entry trigger**:

| Trigger | Condition |
| --- | --- |
| `PULLBACK` | Previous bar closed below EMA20, current bar closed back above it |
| `BREAKOUT` | Close beyond the prior 20-bar high (long) or low (short) |
| `RECLAIM` | Price regained (long) or lost (short) EMA50 |

If no trigger fires the pair is **ARMED** — trending but not yet tradeable.

### Risk model

All distances scale with each coin's own volatility:

```
stop   = entry ∓ 1.5 × ATR(14) on the 15M
TP1/TP2/TP3 = entry ± 1R / 2R / 3R
size  = (account × risk%) ÷ |entry − stop|
```

Position size is solved so a stop-out always costs exactly the configured risk
percentage, whatever the coin's price or volatility.

### Quality grade

Blends 1H score (40), 1H ADX (20), 15M score (25) and payoff (15), then penalises
chop and wide stops. A stop wider than 4% of price is capped at grade C — a setup
you cannot size tightly is not a good setup.

### Sanity check

`backtest_signals.py` replays the trigger logic over recent history to confirm it
reaches TP1 before the stop more often than not. Across eight large pairs the
long side wins 52–86% of resolved trades on 1R targets.

This is a rough check, not a rigorous backtest — it approximates 1H regime with an
EMA proxy rather than the full factor score, ignores fees, funding and slippage,
and covers a limited window. Treat it as evidence the logic is not noise, not as a
performance claim.

---

## Quick start

```bash
pip install -r requirements.txt

./refresh.sh                            # scan all pairs → rebuild dashboard
python3 monitor.py                      # live CLI, top 40 by volume, 60s refresh
python3 monitor.py --all                # every USDT perpetual
python3 monitor.py --min-vol 10000000   # only $10M+ 24h turnover
python3 monitor.py --json               # machine-readable output
```

Open `crypto_trend_filter_all.html` (trend filter) and `signal_engine_dashboard.html`
(entries, stops, targets, sizing) in a browser after running `refresh.sh`.

### Signal lifecycle — signals now close

Every signal the engine fires is written to a **ledger** (`.codebuddy/signals_ledger.json`)
with its entry, stop and targets frozen at trigger time. Each subsequent closed
15M candle is checked against them, so a signal resolves to:

| Status | Meaning |
| --- | --- |
| `LIVE` | triggered, still inside entry→TP3 range |
| `STOPPED` | stop was hit · `−1.0R` |
| `TP1` / `TP2` | first/second target reached · `+1R` / `+2R` |
| `TARGET` | final target reached · `+3R` |
| `EXPIRED` | neither target nor stop reached within the window |

Without this a card could sit "open" forever — a setup that had already blown
through its stop still looked live. If one candle touches both the stop and a
target, the stop wins: the intrabar path is unknown, so the conservative
assumption applies.

The mobile dashboard has a **Results** tab showing the ledger history —
closed count, win rate, total R, a per-trigger breakdown, and the most recent
closed signals.

```bash
python3 seed_ledger.py 7 10000000   # backfill 7 days of history
python3 signal_ledger.py --stats    # win rate / R summary
```

### Closed bars only

Binance's klines API returns the **still-forming candle** as the last element.
Its "close" is a live tick that can still move, so a signal triggered on that
bar is not reproducible — the entry price can vanish within minutes. Every
reading in this system now uses bars that have actually closed
(`fetch_klines(..., drop_incomplete=True)`).

`RECLAIM` also requires the close to land at least **0.25% past EMA50**. A bare
wick through a moving average is not a reclaim — without that filter, an EMA50
cross fired on QNT 13 times in 500 bars.

### On a phone

**Live URL:** **https://malikgojra85-lab.github.io/crypto-trend-filter/**

That is a permanent address that works on any network — no server needed. Open it
on your phone, then **Share → Add to Home Screen** (Safari) or **⋮ → Add to Home
screen** (Chrome). It then launches fullscreen with no browser chrome, and the
bottom tab bar switches between Signals and Trend.

| URL | Page |
| --- | --- |
| `/` | Launcher — two big tiles into the pages below |
| `/signals_mobile.html` | Signal cards: stop / entry / TP1 big, size + risk, tap-to-expand reasoning |
| `/trend_mobile.html` | All 522 pairs, 1H + 15M score bars per card |

`refresh.sh` also builds a **mobile-first** set of pages locally:

Mobile-specific behaviour: horizontal scrolling filter rails, 36–40px tap targets,
sticky header, bottom tab bar, `safe-area-inset` padding for notched phones, and
no horizontal overflow down to 360px. Below 560px the layout is a single column;
above it, cards fall into a 2–3 column grid.

### Keeping the published site fresh

```bash
./refresh.sh 10000000 --publish
```

Scans live data, rebuilds every dashboard, copies them into `docs/`, and pushes.
GitHub Pages redeploys in about a minute. Plain `./refresh.sh` only writes local
files; `--publish` is what updates the public URL.

To rebuild only the desktop pages: `./refresh.sh 10000000 --desktop-only`.

### Single pair from Python

```python
import json
from trend_engine import analyse, to_json

r = analyse("BTCUSDT")
print(json.loads(to_json(r)))
```

`analyse()` returns `{"htf": TrendResult, "ltf": TrendResult, "confluence": {...}, "data": {...}}`.
`data` holds the raw 1H and 15M candle frames if you want to plot them.

---

## Files

| File | Purpose |
| --- | --- |
| `trend_engine.py` | Core engine — indicators, scoring, veto logic, parallel batch scan |
| `monitor.py` | Live CLI monitor (interval refresh, JSON output, volume filters) |
| `signal_engine.py` | Signal layer — triggers, ATR stops, R-multiple targets, position sizing, grading |
| `signal_monitor.py` | Live signal CLI (same options as the trend monitor) |
| `backtest_signals.py` | Historical sanity check of the trigger logic |
| `build_live.py` | Rescan the full universe from live data → JSON |
| `build_all.py` | Render the scan JSON → dashboard HTML |
| | `build_signals.py` | Render the signal dashboard |
| `build_trend_mobile.py` | Render the scan JSON → mobile trend dashboard |
| `build_signals_mobile.py` | Render the signal JSON → mobile signal dashboard |
| `signal_ledger.py` | Persistent signal lifecycle — record, resolve, report win rate |
| `build_signals_tracked.py` | Scan + ledger maintenance (writes `.codebuddy/signals.json`) |
| `seed_ledger.py` | Backfill the ledger with N days of historical signals |
| `index_mobile.html` | Mobile launcher page (source; copied to `index.html` by `refresh.sh`) |
| `docs/` | Committed copy of the dashboards — this is what GitHub Pages serves |
| `refresh.sh` | Scan everything → rebuild all dashboards (`--publish` also pushes) |

Generated HTML snapshots are gitignored — rebuild with `./refresh.sh`.

---

## Signal dashboard

`signal_engine_dashboard.html` shows actionable signals with full risk levels.

- Summary tiles: live signals, long/short split, armed count, grade A/B count, total risk
- Filters: live / all / long / short / grade A / grade A+B / breakout / pullback
- Per-card: entry, stop, TP1–TP3, position size, notional, risk amount, R:R
- Progress bar showing how far price has moved from entry toward TP1
- Expandable "Why this signal" with the reasoning and any warnings

---

## Dashboard

`crypto_trend_filter_all.html` covers all 522 pairs and renders in under a second.

- Summary tiles: bullish / bearish / sideways counts per timeframe, aligned signals
- Strongest bullish and bearish 1H readings at a glance
- Filters: 1H bullish / bearish / sideways, aligned long, aligned short
- Liquidity filter: any / $1M+ / $10M+ / $50M+
- Symbol search, sort by score or 24h volume
- Expandable factor table per card, showing every factor's raw value and weighted contribution

---

## Liquidity warning

Median 24h turnover across the full universe is only about **$2.3M**, and 115 pairs
trade under $1M. The dashboard defaults to showing everything, so micro-caps appear
next to majors. Use the volume filter before acting on any signal — below $1M,
wick-outs and slippage dominate whatever edge the trend reading might offer.

The `$20M+` subset is the practical screening level: roughly 79 pairs, typically
~19 aligned longs and ~6 aligned shorts.

## Configuration

- `trend_engine.USE_FUTURES` — `True` (default) uses the Binance Futures API;
  set to `False` for spot.
- `list_futures_symbols(min_quote_volume)` — filter the universe by 24h turnover
  at discovery time.
- Thresholds live in `score_timeframe()`: the `±22` neutral band, the `61.8`
  chop veto, and the `18` ADX floor.

---

Not financial advice. Trend classifications are mechanical readings of price
structure, not recommendations.
