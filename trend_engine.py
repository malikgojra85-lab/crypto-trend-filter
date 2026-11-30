"""
Crypto Trend Filter Engine
==========================
Fetches OHLCV from Binance, computes a multi-factor trend score on 1H and 15M
timeframes, and classifies each as BULLISH / BEARISH / SIDEWAYS.

Factors (per timeframe):
  1. EMA stack         EMA20 vs EMA50 vs EMA200  -> direction + order
  2. EMA20 slope       normalised % change over N bars -> momentum
  3. ADX / DMI         trend strength + +DI/-DI dominance
  4. Price structure   position vs EMA20, higher-highs/higher-lows
  5. Supertrend (ATR)  ATR trailing stop direction
  6. MACD histogram    momentum sign
  7. Choppiness Index  sideways detector (low directional movement)

Each factor votes between -1 and +1 with a weight. Weighted sum -> score in
[-100, +100]. Then an ADX / chop veto forces SIDEWAYS when there is no real
trend, and a conviction gate keeps marginal scores in SIDEWAYS.
"""

import json
import time
import urllib.request
import urllib.parse
from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd

BINANCE = "https://api.binance.com/api/v3"
FAPI = "https://fapi.binance.com/fapi/v1"

# Use USDT-margined perpetual futures by default
USE_FUTURES = True


def _base() -> str:
    return FAPI if USE_FUTURES else BINANCE


def list_futures_symbols(min_quote_volume: float = 0.0) -> list:
    """All TRADING USDT-margined perpetual contracts on Binance Futures.

    min_quote_volume filters out illiquid names (24h USDT turnover).
    """
    url = f"{FAPI}/exchangeInfo"
    with urllib.request.urlopen(url, timeout=25) as r:
        info = json.loads(r.read().decode())
    syms = [s["symbol"] for s in info["symbols"]
            if s.get("quoteAsset") == "USDT"
            and s.get("contractType") == "PERPETUAL"
            and s.get("status") == "TRADING"]
    if min_quote_volume > 0:
        with urllib.request.urlopen(f"{FAPI}/ticker/24hr", timeout=25) as r:
            tk = json.loads(r.read().decode())
        vol = {t["symbol"]: float(t["quoteVolume"]) for t in tk}
        syms = [s for s in syms if vol.get(s, 0) >= min_quote_volume]
    return sorted(syms)


# ----------------------------------------------------------------------------
# Data layer
# ----------------------------------------------------------------------------
def fetch_klines(symbol: str, interval: str, limit: int = 500,
                 drop_incomplete: bool = True) -> pd.DataFrame:
    """Fetch OHLCV candles from Binance (futures if USE_FUTURES else spot).

    Binance returns the *still-forming* candle as the final element of the
    klines array. Its close is a live tick that can still move, so any
    indicator or trigger evaluated on it is not reproducible and the "close"
    it produces may never exist. By default that bar is dropped so every
    reading is based on a candle that has actually closed.
    """
    q = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "limit": limit})
    url = f"{_base()}/klines?{q}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                raw = json.loads(r.read().decode())
            if not isinstance(raw, list) or not raw:
                raise ValueError(f"empty/invalid payload: {str(raw)[:120]}")
            break
        except Exception as e:
            if attempt == 3:
                raise RuntimeError(f"fetch failed for {symbol} {interval}: {e}")
            time.sleep(0.4 * (2 ** attempt))
    df = pd.DataFrame(raw, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "qav", "trades", "tbb", "tbq", "ignore"])
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["dt"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df["close_dt"] = pd.to_datetime(df["close_time"], unit="ms", utc=True)

    if drop_incomplete and len(df):
        # A bar is complete only once its close_time is in the past.
        now = pd.Timestamp.now(tz="UTC")
        df = df[df["close_dt"] <= now].reset_index(drop=True)

    return df[["dt", "open", "high", "low", "close", "volume"]].reset_index(drop=True)


# ----------------------------------------------------------------------------
# Indicators (pure pandas/numpy, no TA-lib dependency)
# ----------------------------------------------------------------------------
def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"],
                    (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def adx_dmi(df: pd.DataFrame, n: int = 14):
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = atr(df, n) * 0  # placeholder to align
    pc = df["close"].shift(1)
    trs = pd.concat([df["high"] - df["low"],
                     (df["high"] - pc).abs(),
                     (df["low"] - pc).abs()], axis=1).max(axis=1)
    atr_s = trs.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr_s
    mdi = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr_s
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    adx = dx.ewm(alpha=1 / n, adjust=False).mean()
    return adx, pdi, mdi


def supertrend(df: pd.DataFrame, n: int = 10, mult: float = 3.0):
    a = atr(df, n)
    hl2 = (df["high"] + df["low"]) / 2
    upper = hl2 + mult * a
    lower = hl2 - mult * a
    close = df["close"].values
    ub = upper.values.copy()
    lb = lower.values.copy()
    direction = np.ones(len(df))  # 1 = up (bullish), -1 = down
    final_ub = ub.copy()
    final_lb = lb.copy()
    for i in range(1, len(df)):
        final_ub[i] = ub[i] if (ub[i] < final_ub[i - 1] or close[i - 1] > final_ub[i - 1]) else final_ub[i - 1]
        final_lb[i] = lb[i] if (lb[i] > final_lb[i - 1] or close[i - 1] < final_lb[i - 1]) else final_lb[i - 1]
        if direction[i - 1] == 1 and close[i] < final_lb[i]:
            direction[i] = -1
        elif direction[i - 1] == -1 and close[i] > final_ub[i]:
            direction[i] = 1
        else:
            direction[i] = direction[i - 1]
    return pd.Series(direction, index=df.index)


def macd(s: pd.Series, fast=12, slow=26, sig=9):
    line = ema(s, fast) - ema(s, slow)
    signal = ema(line, sig)
    return line, signal, line - signal


def choppiness(df: pd.DataFrame, n: int = 14) -> pd.Series:
    trs = (df["high"] - df["low"])
    pc = df["close"].shift(1)
    tr = pd.concat([trs, (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    atr_sum = tr.rolling(n).sum()
    rng = df["high"].rolling(n).max() - df["low"].rolling(n).min()
    ci = 100 * np.log10((atr_sum / rng.replace(0, np.nan))) / np.log10(n)
    return ci.clip(0, 100)


# ----------------------------------------------------------------------------
# Scoring
# ----------------------------------------------------------------------------
@dataclass
class Factor:
    name: str
    raw: float          # -1..+1
    weight: float
    detail: str

    @property
    def contribution(self) -> float:
        return self.raw * self.weight


@dataclass
class TrendResult:
    symbol: str
    timeframe: str
    price: float
    score: float                     # -100..+100
    state: str                       # BULLISH / BEARISH / SIDEWAYS
    strength: str                    # label
    adx: float
    chop: float
    atr_pct: float
    factors: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    last_bar: str = ""


def score_timeframe(symbol: str, tf: str, df: pd.DataFrame) -> TrendResult:
    c = df["close"]
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    adx, pdi, mdi = adx_dmi(df)
    st_dir = supertrend(df)
    _, _, hist = macd(c)
    ci = choppiness(df)
    a = atr(df, 14)

    i = -1
    price = c.iloc[i]
    factors = []

    # 1) EMA stack (-1..+1)
    stack = 0.0
    if e20.iloc[i] > e50.iloc[i] > e200.iloc[i]:
        stack, sd = 1.0, "EMA20 > EMA50 > EMA200 (perfect bull stack)"
    elif e20.iloc[i] < e50.iloc[i] < e200.iloc[i]:
        stack, sd = -1.0, "EMA20 < EMA50 < EMA200 (perfect bear stack)"
    elif e20.iloc[i] > e50.iloc[i]:
        stack, sd = 0.5, "EMA20 above EMA50 but EMA200 not aligned"
    elif e20.iloc[i] < e50.iloc[i]:
        stack, sd = -0.5, "EMA20 below EMA50 but EMA200 not aligned"
    else:
        stack, sd = 0.0, "EMA compressing"
    factors.append(Factor("EMA stack", stack, 0.24, sd))

    # 2) EMA20 slope over lookback scaled by ATR
    look = 10 if tf in ("15m", "5m") else 8
    slope_pct = (e20.iloc[i] - e20.iloc[i - look]) / e20.iloc[i - look] * 100
    norm = np.clip(slope_pct / 1.2, -1, 1)
    factors.append(Factor("EMA20 slope", float(norm), 0.16,
                          f"{slope_pct:+.2f}% over last {look} bars"))

    # 3) ADX / DMI
    a_now = float(adx.iloc[i])
    dmi_dir = float(np.clip((pdi.iloc[i] - mdi.iloc[i]) / 25.0, -1, 1))
    adx_conf = float(np.clip((a_now - 15) / 20.0, 0, 1))  # 0 at ADX15 -> 1 at ADX35
    factors.append(Factor("ADX / DMI", dmi_dir * adx_conf, 0.20,
                          f"ADX {a_now:.1f}, +DI {pdi.iloc[i]:.1f} / -DI {mdi.iloc[i]:.1f}"))

    # 4) Supertrend
    stv = float(st_dir.iloc[i])
    st_len = 0
    for k in range(len(st_dir) - 1, 0, -1):
        if st_dir.iloc[k] == stv:
            st_len += 1
        else:
            break
    factors.append(Factor("Supertrend", stv * 0.9, 0.16,
                          f"{'UP' if stv > 0 else 'DOWN'} for {st_len} bars"))

    # 5) MACD histogram
    hv = float(hist.iloc[i])
    h_norm = float(np.clip(hv / (float(a.iloc[i]) * 0.6 + 1e-9), -1, 1))
    factors.append(Factor("MACD hist", h_norm, 0.14,
                          f"hist {hv:+.4f}"))

    # 6) Price vs EMA20 + structure
    dev = (price - e20.iloc[i]) / e20.iloc[i] * 100
    pv = float(np.clip(dev / 1.0, -1, 1))
    # recent swing structure
    w = 30 if tf != "15m" else 40
    hh = df["high"].iloc[-w:].max()
    ll = df["low"].iloc[-w:].min()
    prev_hh = df["high"].iloc[-2 * w:-w].max()
    prev_ll = df["low"].iloc[-2 * w:-w].min()
    struct = 0.0
    if hh > prev_hh and ll > prev_ll:
        struct, sdet = 1.0, "higher highs + higher lows"
    elif hh < prev_hh and ll < prev_ll:
        struct, sdet = -1.0, "lower highs + lower lows"
    else:
        struct, sdet = 0.0, "overlapping swings (no structure)"
    combined = float(np.clip(0.55 * pv + 0.45 * struct, -1, 1))
    factors.append(Factor("Price structure", combined, 0.10,
                          f"{dev:+.2f}% vs EMA20; {sdet}"))

    # weighted score
    total_w = sum(f.weight for f in factors)
    score = sum(f.contribution for f in factors) / total_w * 100

    # ---- veto / gate logic ----
    chop_v = float(ci.iloc[i])
    atr_pct = float(a.iloc[i] / price * 100)
    notes = []
    state = "SIDEWAYS"
    # hard sideways: strong chop or dead ADX
    if chop_v > 61.8 or a_now < 18:
        state = "SIDEWAYS"
        if chop_v > 61.8:
            notes.append(f"Choppiness {chop_v:.1f} > 61.8 -> no directional regime")
        if a_now < 18:
            notes.append(f"ADX {a_now:.1f} < 18 -> trend too weak to trade")
    else:
        if score >= 22:
            state = "BULLISH"
        elif score <= -22:
            state = "BEARISH"
        else:
            state = "SIDEWAYS"
            notes.append(f"Score {score:+.1f} inside neutral band (-22..+22)")

    mag = abs(score)
    if state == "SIDEWAYS":
        strength = "Ranging"
    elif mag >= 65 and a_now >= 28:
        strength = "Strong"
    elif mag >= 40:
        strength = "Moderate"
    else:
        strength = "Weak"

    return TrendResult(
        symbol=symbol, timeframe=tf, price=price, score=round(score, 1),
        state=state, strength=strength, adx=round(a_now, 1),
        chop=round(chop_v, 1), atr_pct=round(atr_pct, 2),
        factors=factors, notes=notes,
        last_bar=str(df["dt"].iloc[-1]),
    )


# ----------------------------------------------------------------------------
# Multi-timeframe confluence
# ----------------------------------------------------------------------------
def confluence(htf: TrendResult, ltf: TrendResult) -> dict:
    """1H sets bias, 15M sets entry timing."""
    if htf.state == "BULLISH" and ltf.state == "BULLISH":
        verdict, align = "STRONG LONG", "Aligned"
    elif htf.state == "BEARISH" and ltf.state == "BEARISH":
        verdict, align = "STRONG SHORT", "Aligned"
    elif htf.state == "BULLISH" and ltf.state == "SIDEWAYS":
        verdict, align = "LONG BIAS - WAIT", "HTF only"
    elif htf.state == "BEARISH" and ltf.state == "SIDEWAYS":
        verdict, align = "SHORT BIAS - WAIT", "HTF only"
    elif htf.state == "SIDEWAYS" and ltf.state == "BULLISH":
        verdict, align = "EARLY LONG / NO HTF SUPPORT", "Conflicting"
    elif htf.state == "SIDEWAYS" and ltf.state == "BEARISH":
        verdict, align = "EARLY SHORT / NO HTF SUPPORT", "Conflicting"
    elif htf.state == "BULLISH" and ltf.state == "BEARISH":
        verdict, align = "PULLBACK IN UPTREND", "Conflicting"
    elif htf.state == "BEARISH" and ltf.state == "BULLISH":
        verdict, align = "BOUNCE IN DOWNTREND", "Conflicting"
    else:
        verdict, align = "NO TRADE - BOTH RANGING", "Aligned (flat)"
    return {"verdict": verdict, "alignment": align}


def analyse(symbol: str = "BTCUSDT", htf: str = "1h", ltf: str = "15m") -> dict:
    d1 = fetch_klines(symbol, htf, 500)
    d2 = fetch_klines(symbol, ltf, 500)
    r1 = score_timeframe(symbol, htf, d1)
    r2 = score_timeframe(symbol, ltf, d2)
    return {"htf": r1, "ltf": r2, "confluence": confluence(r1, r2), "data": {"1h": d1, "15m": d2}}


def analyse_many(symbols, htf: str = "1h", ltf: str = "15m",
                 workers: int = 8, progress=None) -> tuple:
    """Analyse a large list of symbols in parallel.

    Returns (results, errors) where results is a list of the same dict shape
    as analyse() minus the raw candle frames (kept memory-light for 500+ pairs).
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    results, errors = [], []

    def work(s):
        d1 = fetch_klines(s, htf, 500)
        d2 = fetch_klines(s, ltf, 500)
        if len(d1) < 210 or len(d2) < 210:
            raise ValueError(f"insufficient history ({len(d1)}/{len(d2)} bars)")
        r1 = score_timeframe(s, htf, d1)
        r2 = score_timeframe(s, ltf, d2)
        return {"htf": r1, "ltf": r2, "confluence": confluence(r1, r2)}

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, s): s for s in symbols}
        done = 0
        for f in as_completed(futs):
            s = futs[f]
            done += 1
            try:
                results.append(f.result())
            except Exception as e:
                errors.append({"symbol": s, "error": str(e)})
            if progress and done % 25 == 0:
                progress(done, len(symbols))
    order = {s: i for i, s in enumerate(symbols)}
    results.sort(key=lambda r: order.get(r["htf"].symbol, 1e9))
    return results, errors


def to_json(res: dict) -> str:
    out = {
        "htf": {**asdict(res["htf"]), "factors": [asdict(f) | {"contribution": round(f.contribution, 2)} for f in res["htf"].factors]},
        "ltf": {**asdict(res["ltf"]), "factors": [asdict(f) | {"contribution": round(f.contribution, 2)} for f in res["ltf"].factors]},
        "confluence": res["confluence"],
    }
    return json.dumps(out, indent=2, default=str)


if __name__ == "__main__":
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "BTCUSDT"
    r = analyse(sym)
    print(to_json(r))
