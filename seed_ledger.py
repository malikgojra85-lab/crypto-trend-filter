"""
Backfill the signal ledger from historical candles.

  python3 seed_ledger.py [days] [min_vol]

Walks back through 15M bars for each liquid pair, replays the trigger
logic bar by bar, and records every signal that WOULD have fired. Each is
then resolved against the bars that followed, so the ledger starts with
real closed outcomes instead of an empty history.

This is a research tool for validating the trigger logic — it is not a
performance claim (no fees, funding or slippage are modelled).
"""
import sys
import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd

from trend_engine import fetch_klines, list_futures_symbols, ema, atr, score_timeframe
import signal_ledger as L

DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 7
MINVOL = float(sys.argv[2]) if len(sys.argv) > 2 else 10_000_000
BARS_BACK = DAYS * 96  # 15M bars in N days


def replay(symbol: str, d1h: pd.DataFrame, d15: pd.DataFrame) -> list:
    """Replay the trigger logic over history, returning closed trades."""
    c = d15["close"]
    e20, e50 = ema(c, 20), ema(c, 50)
    a = atr(d15, 14)

    out = []
    start = max(210, len(d15) - BARS_BACK)
    end = len(d15) - 2  # leave room for the bars after the entry

    for i in range(start, end):
        # 1H regime approximated with an EMA proxy (the live engine uses the
        # full factor score; the proxy keeps this a cheap sanity check).
        htf_px = float(d1h["close"].iloc[min(len(d1h) - 1,
                         int(i / 96 * len(d1h) / max(1, len(d15)) * len(d1h) / len(d15) * 24))]) \
            if len(d1h) else 0
        # simpler and more robust: use the 15M EMA50 slope as the 1H proxy
        ema200_1h = ema(d1h["close"], 50)
        if len(d1h) < 210:
            continue
        h = int(i / 96 * (len(d1h) / 24)) if len(d1h) else 0
        h = max(0, min(len(d1h) - 1, int(i * len(d1h) / (len(d15) * 4))))
        hp = float(d1h["close"].iloc[h])
        hema = float(ema200_1h.iloc[h])
        if hp > hema * 1.002:
            side = "LONG"
        elif hp < hema * 0.998:
            side = "SHORT"
        else:
            continue

        price = float(c.iloc[i])
        prior_hi = d15["high"].iloc[i - 20:i].max()
        prior_lo = d15["low"].iloc[i - 20:i].min()
        prev_c = float(c.iloc[i - 1])
        prev_e20 = float(e20.iloc[i - 1]); cur_e20 = float(e20.iloc[i])
        prev_e50 = float(e50.iloc[i - 1]); cur_e50 = float(e50.iloc[i])

        trig = None
        if side == "LONG":
            if price > prior_hi:
                trig = "BREAKOUT"
            elif prev_c < prev_e20 and price > cur_e20:
                trig = "PULLBACK"
            elif prev_c < prev_e50 and price > cur_e50 and price >= cur_e50 * 1.0025:
                trig = "RECLAIM"
        else:
            if price < prior_lo:
                trig = "BREAKOUT"
            elif prev_c > prev_e20 and price < cur_e20:
                trig = "PULLBACK"
            elif prev_c > prev_e50 and price < cur_e50 and price <= cur_e50 * 0.9975:
                trig = "RECLAIM"

        if not trig:
            continue

        a15 = float(a.iloc[i])
        if not np.isfinite(a15) or a15 <= 0:
            continue
        risk = 1.5 * a15
        if side == "LONG":
            stop = price - risk
            targets = [price + r * risk for r in (1.0, 2.0, 3.0)]
        else:
            stop = price + risk
            targets = [price - r * risk for r in (1.0, 2.0, 3.0)]

        out.append({
            "symbol": symbol, "side": side, "trigger": trig,
            "entry": price, "stop": stop, "targets": targets,
            "size_qty": 0, "size_notional": 0, "risk_amount": 0,
            "grade": "", "quality": 0.0,
            "bar_time": str(d15["dt"].iloc[i]),
            "status": "OPEN", "exit_price": 0.0, "pnl_r": 0.0,
            "bars_held": 0, "closed_at": "",
        })
    return out


def main():
    syms = list_futures_symbols(MINVOL)
    print(f"backfilling {DAYS}d over {len(syms)} pairs (min vol ${MINVOL:,.0f})", flush=True)

    records = []
    candles = {}

    def work(s):
        d1h = fetch_klines(s, "1h", 500)
        d15 = fetch_klines(s, "15m", 500)
        return s, d1h, d15

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(work, s) for s in syms]
        for i, f in enumerate(as_completed(futs), 1):
            try:
                s, d1h, d15 = f.result()
                if len(d1h) < 210 or len(d15) < 210:
                    continue
                candles[s] = d15
                records.extend(replay(s, d1h, d15))
            except Exception:
                pass
            if i % 25 == 0:
                print(f"  {i}/{len(syms)} · {len(records)} signals", flush=True)

    print(f"replayed {len(records)} historical signals")

    # Build the ledger, keyed so duplicates collapse.
    ledger = L.load()
    added = 0
    for r in records:
        k = L.key_for(r["symbol"], r["side"], r["bar_time"])
        if k not in ledger:
            ledger[k] = r
            added += 1
    print(f"ledger: added {added} · {len(ledger)} total")

    resolved = L.resolve_open(ledger, candles)
    print(f"ledger: resolved {resolved}")
    L.save(ledger)

    st = L.stats(ledger)
    print(f"\nledger stats:")
    for k, v in st.items():
        print(f"  {k:14s} {v}")


if __name__ == "__main__":
    main()
