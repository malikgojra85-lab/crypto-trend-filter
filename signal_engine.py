"""
Crypto Signal Engine
====================
Turns the trend filter's 1H/15M classification into concrete trade signals:
entry price, stop loss, take-profit ladder, position size and R:R.

Design
------
The trend filter answers "which way is the market going". This layer answers
"where do I get in, where is my stop, and where do I take profit".

Signal state machine per symbol:

    NO_TREND     1H is SIDEWAYS or vetoed -> nothing to do
    ARMED        1H trends, 15M not yet triggered -> wait for pullback/breakout
    TRIGGERED    15M fired an entry event -> actionable now
    IN_POSITION  an entry exists and price is between stop and final target
    STOPPED     price hit the stop
    TARGET      price reached final take-profit
    EXPIRED     signal aged out without triggering

Entry triggers (15M, only valid when 1H agrees):
  1. PULLBACK     price dips to EMA20 zone in an uptrend and closes back above it
  2. BREAKOUT     price closes above the recent swing high (long) / below swing low
  3. RECLAIM      price closes back above EMA50 after being below it

Risk model (all ATR-based, so it adapts to each coin's volatility):
  stop      = entry -/+ (k_atr * ATR15)   (default 1.5)
  tp1/tp2/tp3 = entry +/- R multiples (1R, 2R, 3R by default)
  size      = risk_amount / |entry - stop|

Every signal also carries a quality grade built from the 1H score, 15M score,
ADX, and chop, plus R:R to the final target.
"""

import json
from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd

from trend_engine import (
    atr, ema, supertrend, macd, adx_dmi, choppiness,
    fetch_klines, score_timeframe, confluence,
)

# ---- defaults -------------------------------------------------------------
K_ATR_STOP = 1.5          # stop distance in 15M ATR
R_MULTIPLES = (1.0, 2.0, 3.0)
RISK_PCT = 1.0            # % of account risked per trade
ACCOUNT = 10_000.0
MAX_SIGNAL_AGE_BARS = 8   # 15M bars before an armed signal expires
RECLAIM_MIN_PCT = 0.25    # min % beyond EMA50 for a RECLAIM to count


@dataclass
class TradeSignal:
    symbol: str
    side: str                  # LONG / SHORT / NONE
    state: str                 # ARMED / TRIGGERED / IN_POSITION / ...
    trigger: str               # PULLBACK / BREAKOUT / RECLAIM / NONE
    price: float
    entry: float
    stop: float
    targets: list = field(default_factory=list)
    risk_pct: float = 0.0      # stop distance as % of entry
    rr_final: float = 0.0      # R:R to last target
    size_qty: float = 0.0
    size_notional: float = 0.0
    risk_amount: float = 0.0
    grade: str = ""            # A / B / C / D
    quality: float = 0.0       # 0..100
    htf_state: str = ""
    ltf_state: str = ""
    htf_score: float = 0.0
    ltf_score: float = 0.0
    adx_1h: float = 0.0
    adx_15m: float = 0.0
    atr_pct: float = 0.0
    reasons: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    bar_time: str = ""
    # --- lifecycle (added when signals began tracking their own outcome) ---
    status: str = ""         # LIVE / STOPPED / TP1 / TARGET / EXPIRED
    status_note: str = ""    # human-readable reason for the status
    exit_price: float = 0.0
    pnl_r: float = 0.0       # realised R multiple (negative = stopped out)
    bars_held: int = 0
    closed_at: str = ""


def _grade(quality: float, risk_pct: float = 0.0) -> str:
    g = "A" if quality >= 78 else "B" if quality >= 62 else "C" if quality >= 45 else "D"
    # a stop beyond 4% of price is not an A/B setup regardless of trend score
    if risk_pct > 4 and g in ("A", "B"):
        return "C"
    if risk_pct > 2.5 and g == "A":
        return "B"
    return g


def _quality(htf, ltf, rr: float, risk_pct: float = 0.0) -> tuple:
    """Blend trend agreement, strength and payoff into 0-100."""
    q = 0.0
    reasons = []
    # 1H conviction (0-40)
    q += min(abs(htf.score) / 100, 1.0) * 40
    # 1H ADX strength (0-20)
    q += np.clip((htf.adx - 18) / 22, 0, 1) * 20
    # 15M confirmation (0-25)
    q += min(abs(ltf.score) / 100, 1.0) * 25
    # payoff (0-15)
    q += np.clip((rr - 1.5) / 1.5, 0, 1) * 15
    # penalty for chop in either frame
    if ltf.chop > 58:
        q -= 8
        reasons.append("15M choppy")
    if htf.chop > 58:
        q -= 8
        reasons.append("1H choppy")
    # penalty for a stop so wide it is hard to size / likely to be wicked
    if risk_pct > 4:
        q -= 15
        reasons.append(f"wide stop {risk_pct:.1f}%")
    elif risk_pct > 2.5:
        q -= 8
        reasons.append(f"elevated stop {risk_pct:.1f}%")
    return float(np.clip(q, 0, 100)), reasons


def _swing(df: pd.DataFrame, look: int = 20):
    return df["high"].iloc[-look:].max(), df["low"].iloc[-look:].min()


def _trigger_long(df: pd.DataFrame, i: int = -1, lookback: int = 6) -> tuple:
    """Return (trigger_name, note) if a long entry event is present on bar i."""
    c = df["close"]
    e20, e50 = ema(c, 20), ema(c, 50)
    a = atr(df, 14)

    price = float(c.iloc[i])

    # BREAKOUT: close above prior swing high (donchian, excluding current bar)
    prior_hi = df["high"].iloc[i - 20:i].max()
    if price > prior_hi:
        return "BREAKOUT", f"closed above 20-bar high {prior_hi:.6g}"

    # PULLBACK: price must have closed BELOW EMA20 recently, then reclaimed it.
    # The reclaim must be the CROSSING itself (previous bar below, current bar
    # above) so a single dip produces exactly one signal, not one per bar.
    prev_c = df["close"].iloc[i - 1]
    prev_e = e20.iloc[i - 1]
    cur_e = e20.iloc[i]
    if prev_c < prev_e and price > cur_e:
        # how deep was the dip?
        depth = min(6, next((k for k in range(1, 7)
                             if df["close"].iloc[i - k] < e20.iloc[i - k]), 1))
        return "PULLBACK", f"closed back above EMA20 after dipping below it ({depth}b)"

    # RECLAIM: was below EMA50, now above.
    # A bare wick through the average is not a reclaim — price must have
    # closed a meaningful distance above EMA50, otherwise every choppy
    # crossing of a moving average would fire a signal.
    if df["close"].iloc[i - 1] < e50.iloc[i - 1] and price > e50.iloc[i]:
        if price < e50.iloc[i] * (1 + RECLAIM_MIN_PCT / 100):
            return "NONE", ""
        return "RECLAIM", f"reclaimed EMA50 ({price:.6g} vs {e50.iloc[i]:.6g})"

    return "NONE", ""


def _trigger_short(df: pd.DataFrame, i: int = -1, lookback: int = 6) -> tuple:
    c = df["close"]
    e20, e50 = ema(c, 20), ema(c, 50)
    a = atr(df, 14)
    price = float(c.iloc[i])

    prior_lo = df["low"].iloc[i - 20:i].min()
    if price < prior_lo:
        return "BREAKOUT", f"closed below 20-bar low {prior_lo:.6g}"

    prev_c = df["close"].iloc[i - 1]
    prev_e = e20.iloc[i - 1]
    cur_e = e20.iloc[i]
    if prev_c > prev_e and price < cur_e:
        depth = min(6, next((k for k in range(1, 7)
                             if df["close"].iloc[i - k] > e20.iloc[i - k]), 1))
        return "PULLBACK", f"closed back below EMA20 after rallying above it ({depth}b)"

    # RECLAIM (short): was above EMA50, now below. Same wick filter as above.
    if df["close"].iloc[i - 1] > e50.iloc[i - 1] and price < e50.iloc[i]:
        if price > e50.iloc[i] * (1 - RECLAIM_MIN_PCT / 100):
            return "NONE", ""
        return "RECLAIM", f"lost EMA50 ({price:.6g} vs {e50.iloc[i]:.6g})"

    return "NONE", ""


def _track_outcome(sig: TradeSignal, d15: pd.DataFrame) -> TradeSignal:
    """Walk forward from the signal bar and decide what happened to it.

    Without this a signal stays "open" forever — the card never resolves,
    so a setup that already blew through its stop still looks live.

    Resolution uses only CLOSED candles and is checked in this order:
      1. stop hit  -> STOPPED   (worst case first: assume the stop filled)
      2. TP1/TP2/TP3 hit -> TP1 / TARGET
      3. still inside the range -> IN_POSITION (open, tracking)
      4. aged out without resolving -> EXPIRED

    If a single bar touches both the stop and a target, the stop wins —
    intrabar path is unknown, so the conservative assumption applies.
    """
    if not sig.targets or sig.entry <= 0 or sig.stop <= 0:
        return sig

    long = sig.side == "LONG"
    entry, stop = sig.entry, sig.stop
    tp1, tp3 = sig.targets[0], sig.targets[-1]
    risk = abs(entry - stop)
    if risk <= 0:
        return sig

    # Bars strictly after the signal bar.
    after = d15.iloc[1:]
    sig.bars_held = 0

    for _, row in after.iterrows():
        sig.bars_held += 1
        hi, lo = float(row["high"]), float(row["low"])

        if long:
            stop_hit = lo <= stop
            tp_hit = hi >= tp1
        else:
            stop_hit = hi >= stop
            tp_hit = lo <= tp1

        if stop_hit:
            sig.status = "STOPPED"
            sig.exit_price = stop
            sig.pnl_r = -1.0
            sig.status_note = f"stop hit at {stop:.6g}"
            sig.state = "STOPPED"
            sig.warnings.insert(0, f"STOPPED OUT — closed {sig.bars_held} bar(s) after entry")
            return sig

        if tp_hit:
            # Which target did we reach?
            reached = 1.0
            for idx, t in enumerate(sig.targets):
                if long and hi >= t:
                    reached = idx + 1
                elif not long and lo <= t:
                    reached = idx + 1
            sig.exit_price = sig.targets[reached - 1]
            sig.pnl_r = reached
            sig.status = "TARGET" if reached >= len(sig.targets) else f"TP{reached}"
            sig.status_note = f"{sig.status} at {sig.exit_price:.6g} ({reached}R)"
            sig.state = "TARGET"
            sig.warnings.insert(0, f"{sig.status} HIT — closed {sig.bars_held} bar(s) after entry")
            return sig

        # Still inside the range — keep tracking.
        close = float(row["close"])
        if long:
            if close <= stop:
                sig.status = "STOPPED"; sig.exit_price = close; sig.pnl_r = -1.0
            elif close >= tp3:
                sig.status = "TARGET"; sig.exit_price = close; sig.pnl_r = len(sig.targets)
            else:
                sig.status = "IN_POSITION"
                sig.state = "IN_POSITION"
                continue
        else:
            if close >= stop:
                sig.status = "STOPPED"; sig.exit_price = close; sig.pnl_r = -1.0
            elif close <= tp3:
                sig.status = "TARGET"; sig.exit_price = close; sig.pnl_r = len(sig.targets)
            else:
                sig.status = "IN_POSITION"
                sig.state = "IN_POSITION"
                continue
        sig.state = sig.status
        sig.status_note = f"{sig.status} at {sig.exit_price:.6g}"
        sig.warnings.insert(0, f"{sig.status} — closed {sig.bars_held} bar(s) after entry")
        return sig

    # Never resolved.
    sig.status = "EXPIRED"
    sig.status_note = f"no target or stop hit within {sig.bars_held} bars"
    sig.state = "EXPIRED"
    sig.pnl_r = 0.0
    sig.warnings.insert(0, "EXPIRED — neither target nor stop reached")
    return sig


def build_signal(symbol: str, account: float = ACCOUNT, risk_pct: float = RISK_PCT,
                 k_stop: float = K_ATR_STOP, d1h: pd.DataFrame = None,
                 d15: pd.DataFrame = None) -> TradeSignal:
    """Full signal for one symbol. Fetches candles unless frames are supplied."""
    if d1h is None:
        d1h = fetch_klines(symbol, "1h", 500)
    if d15 is None:
        d15 = fetch_klines(symbol, "15m", 500)

    htf = score_timeframe(symbol, "1h", d1h)
    ltf = score_timeframe(symbol, "15m", d15)
    price = float(d15["close"].iloc[-1])
    a15 = float(atr(d15, 14).iloc[-1])

    sig = TradeSignal(
        symbol=symbol, side="NONE", state="NO_TREND", trigger="NONE",
        price=price, entry=0.0, stop=0.0,
        htf_state=htf.state, ltf_state=ltf.state,
        htf_score=htf.score, ltf_score=ltf.score,
        adx_1h=htf.adx, adx_15m=ltf.adx, atr_pct=round(a15 / price * 100, 2),
        bar_time=str(d15["dt"].iloc[-1]),
    )

    # ---- gate: 1H must trend, and 15M must not oppose it ----
    if htf.state == "SIDEWAYS":
        sig.reasons.append("1H is SIDEWAYS / vetoed — no directional edge")
        return sig
    if htf.state == "BULLISH" and ltf.state == "BEARISH":
        sig.state = "NO_TREND"
        sig.reasons.append("1H bullish but 15M bearish — conflicting, stand aside")
        return sig
    if htf.state == "BEARISH" and ltf.state == "BULLISH":
        sig.state = "NO_TREND"
        sig.reasons.append("1H bearish but 15M bullish — conflicting, stand aside")
        return sig

    side = "LONG" if htf.state == "BULLISH" else "SHORT"
    trig, note = _trigger_long(d15) if side == "LONG" else _trigger_short(d15)

    if trig == "NONE":
        sig.side = side
        sig.state = "ARMED"
        sig.trigger = "NONE"
        sig.reasons.append(f"1H {htf.state.lower()} — waiting for a 15M pullback or breakout")
        return sig

    # ---- compute levels ----
    if side == "LONG":
        entry = price
        stop = entry - k_stop * a15
        targets = [entry + r * (entry - stop) for r in R_MULTIPLES]
        rr = R_MULTIPLES[-1]
    else:
        entry = price
        stop = entry + k_stop * a15
        targets = [entry - r * (stop - entry) for r in R_MULTIPLES]
        rr = R_MULTIPLES[-1]

    risk_per_unit = abs(entry - stop)
    risk_amount = account * risk_pct / 100
    qty = risk_amount / risk_per_unit if risk_per_unit > 0 else 0.0

    quality, quals = _quality(htf, ltf, rr, risk_per_unit / entry * 100)
    sig.side = side
    sig.state = "TRIGGERED"
    sig.trigger = trig
    sig.entry = round(entry, 8)
    sig.stop = round(stop, 8)
    sig.targets = [round(t, 8) for t in targets]
    sig.risk_pct = round(risk_per_unit / entry * 100, 2)
    sig.rr_final = round(rr, 2)
    sig.size_qty = round(qty, 6)
    sig.size_notional = round(qty * entry, 2)
    sig.risk_amount = round(risk_amount, 2)
    sig.quality = round(quality, 1)
    sig.grade = _grade(quality, sig.risk_pct)
    sig.reasons.append(f"1H {htf.state.lower()} (score {htf.score:+.0f}), 15M {ltf.state.lower()} (score {ltf.score:+.0f})")
    sig.reasons.append(f"15M {trig.lower()}: {note}")
    sig.warnings.extend(quals)
    if ltf.state == "SIDEWAYS":
        sig.warnings.append("15M still sideways — entry is early")
    sig.warnings = list(dict.fromkeys(sig.warnings))  # dedupe, keep order
    return sig


def to_signal_json(s: TradeSignal) -> dict:
    return asdict(s)


if __name__ == "__main__":
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "BTCUSDT"
    print(json.dumps(to_signal_json(build_signal(sym)), indent=2))


def scan_signals(symbols, account: float = ACCOUNT, risk_pct: float = RISK_PCT,
                 k_stop: float = K_ATR_STOP, workers: int = 8,
                 only_actionable: bool = False, progress=None) -> tuple:
    """Build signals for many symbols in parallel.

    Returns (signals, errors). Signals are sorted best-first by state then grade.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    sigs, errors = [], []

    def work(s):
        d1h = fetch_klines(s, "1h", 500)
        d15 = fetch_klines(s, "15m", 500)
        if len(d1h) < 210 or len(d15) < 210:
            raise ValueError("insufficient history")
        return build_signal(s, account=account, risk_pct=risk_pct,
                            k_stop=k_stop, d1h=d1h, d15=d15)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, s): s for s in symbols}
        done = 0
        for f in as_completed(futs):
            s = futs[f]
            done += 1
            try:
                sig = f.result()
                if only_actionable and sig.state != "TRIGGERED":
                    pass
                else:
                    sigs.append(sig)
            except Exception as e:
                errors.append({"symbol": s, "error": str(e)})
            if progress and done % 25 == 0:
                progress(done, len(symbols))

    state_order = {"TRIGGERED": 0, "IN_POSITION": 1, "ARMED": 2, "NO_TREND": 3}
    grade_order = {"A": 0, "B": 1, "C": 2, "D": 3, "": 4}
    sigs.sort(key=lambda x: (state_order.get(x.state, 9),
                             grade_order.get(x.grade, 9),
                             -x.quality))
    return sigs, errors
