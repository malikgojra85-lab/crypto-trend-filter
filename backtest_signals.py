"""Walk-forward sanity check for the signal engine.

For every historical 15M bar, replicate the live logic:
  1. was the 1H regime aligned (EMA20 > EMA50 for longs)?
  2. did a 15M entry trigger fire on that bar?
  3. walking forward, did price reach TP1 (1R) before the ATR stop?

This is a rough sanity check on the trigger logic, NOT a rigorous backtest:
it uses a 1H EMA proxy for regime instead of the full factor score, ignores
fees, funding and slippage, and samples a limited window.

  python3 backtest_signals.py BTCUSDT ETHUSDT ...
"""

import pandas as pd, numpy as np
from trend_engine import fetch_klines, ema, atr, score_timeframe
from signal_engine import _trigger_long, _trigger_short, K_ATR_STOP, R_MULTIPLES

def backtest(symbol, htf="1h", ltf="15m", bars=300):
    d15 = fetch_klines(symbol, ltf, 500)
    d1h = fetch_klines(symbol, htf, 500)
    c15, c1h = d15["close"], d1h["close"]
    e20_1h, e50_1h = ema(c1h,20), ema(c1h,50)
    e20_15, e50_15 = ema(c15,20), ema(c15,50)
    a1 = atr(d1h,14); a15 = atr(d15,14)
    # 1H regime proxy at each 15M bar (approximate: nearest 1H bar)
    res=[]
    n=len(d15)
    for i in range(120, n-20):
        # 1H regime: EMA20 vs EMA50 on the 1H bar that contains this 15M bar
        hidx = min(len(c1h)-1, int(i*len(d15)/len(d1h)))
        if hidx >= len(c1h): break
        h1c = c1h.iloc[hidx]; h1e20=e20_1h.iloc[hidx]; h1e50=e50_1h.iloc[hidx]
        if h1e20 <= h1e50: continue          # only trade with 1H uptrend (long test)
        trig,_ = _trigger_long(d15, i)
        if trig=="NONE": continue
        entry = c15.iloc[i]
        stop = entry - K_ATR_STOP*a15.iloc[i]
        risk = entry-stop
        tp1 = entry + risk*R_MULTIPLES[0]
        # walk forward up to 16 bars
        hit=None
        for j in range(i+1, min(i+17, n)):
            if d15["low"].iloc[j] <= stop: hit="STOP"; break
            if d15["high"].iloc[j] >= tp1: hit="TP1"; break
        res.append(hit)
    if not res: return None
    wins=sum(1 for r in res if r=="TP1"); losses=sum(1 for r in res if r=="STOP")
    return wins, losses, len(res)-wins-losses, wins/(wins+losses) if (wins+losses) else 0

for sym in ["BTCUSDT","ETHUSDT","SOLUSDT","BNBUSDT","DOGEUSDT","XRPUSDT","ADAUSDT","AVAXUSDT"]:
    r = backtest(sym)
    if r:
        w,l,o,wr = r
        print(f"{sym:9s} TP1={w:3d} STOP={l:3d} open={o:3d}  win-rate={wr*100:.1f}%")
