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

## Quick start

```bash
pip install -r requirements.txt

./refresh.sh                            # scan all pairs → rebuild dashboard
python3 monitor.py                      # live CLI, top 40 by volume, 60s refresh
python3 monitor.py --all                # every USDT perpetual
python3 monitor.py --min-vol 10000000   # only $10M+ 24h turnover
python3 monitor.py --json               # machine-readable output
```

Open `crypto_trend_filter_all.html` in a browser after running `refresh.sh`.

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
| `build_live.py` | Rescan the full universe from live data → JSON |
| `build_all.py` | Render the scan JSON → dashboard HTML |
| `refresh.sh` | `build_live.py` + `build_all.py` in one step |

Generated HTML snapshots are gitignored — rebuild with `./refresh.sh`.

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
