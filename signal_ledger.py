"""
Persistent signal ledger
=========================
The signal engine is a *stateless* scanner: every run rebuilds signals from
scratch, so a setup that fired three refreshes ago simply disappears and
reappears. That is why cards could sit "open" forever with no close.

The ledger keeps the actual lifecycle of every signal:

    created  ->  the bar the trigger fired on (entry/stop/targets frozen here)
    tracked  ->  each later closed bar is checked against stop and targets
    closed   ->  STOPPED / TP1 / TARGET / EXPIRED, with realised R

Stored as JSON under .codebuddy/signals_ledger.json. One file, one record per
(symbol, entry_bar_time, side) so a re-trigger on the same bar is idempotent.

Usage
-----
    python3 signal_ledger.py --resolve     # resolve all open signals, print
    python3 signal_ledger.py --stats       # win rate / R summary
"""
import json
import os
from dataclasses import asdict

LEDGER_PATH = "/workspace/.codebuddy/signals_ledger.json"
BAR_MS = {"1h": 3_600_000, "4h": 14_400_000, "15m": 900_000, "5m": 300_000}


# ----------------------------------------------------------------------------
# storage
# ----------------------------------------------------------------------------
def load(path: str = LEDGER_PATH) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save(ledger: dict, path: str = LEDGER_PATH) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(ledger, f, indent=1, default=str)
    os.replace(tmp, path)


def key_for(sym: str, side: str, bar_time: str) -> str:
    return f"{sym}|{side}|{bar_time}"


# ----------------------------------------------------------------------------
# lifecycle
# ----------------------------------------------------------------------------
def record_new(sig, ledger: dict) -> bool:
    """Add a freshly triggered signal to the ledger. Returns True if new."""
    if sig.state != "TRIGGERED" or not sig.targets:
        return False
    k = key_for(sig.symbol, sig.side, sig.bar_time)
    if k in ledger:
        return False
    ledger[k] = {
        "symbol": sig.symbol, "side": sig.side, "trigger": sig.trigger,
        "entry": sig.entry, "stop": sig.stop, "targets": list(sig.targets),
        "size_qty": sig.size_qty, "size_notional": sig.size_notional,
        "risk_amount": sig.risk_amount, "grade": sig.grade,
        "quality": sig.quality, "bar_time": sig.bar_time,
        "status": "OPEN", "exit_price": 0.0, "pnl_r": 0.0,
        "bars_held": 0, "closed_at": "",
    }
    return True


def resolve_open(ledger: dict, candles_by_symbol: dict) -> int:
    """Check every OPEN signal against the candles that followed it.

    candles_by_symbol: {symbol: DataFrame of 15M candles (closed bars)}.
    Returns the number of signals resolved in this pass.
    """
    resolved = 0
    for rec in ledger.values():
        if rec.get("status") != "OPEN":
            continue
        sym = rec["symbol"]
        df = candles_by_symbol.get(sym)
        if df is None or len(df) < 2:
            continue

        entry = rec["entry"]; stop = rec["stop"]
        targets = rec["targets"]
        if not targets or entry <= 0 or stop <= 0:
            rec["status"] = "EXPIRED"
            rec["closed_at"] = ""
            continue

        risk = abs(entry - stop)
        if risk <= 0:
            continue
        long = rec["side"] == "LONG"
        tp1, tp3 = targets[0], targets[-1]

        # Only bars AFTER the entry bar.
        entry_idx = None
        for i in range(len(df) - 1, -1, -1):
            ts = str(df["dt"].iloc[i])
            if ts <= rec["bar_time"]:
                entry_idx = i
                break
        if entry_idx is None:
            continue

        after = df.iloc[entry_idx + 1:]
        if len(after) == 0:
            continue

        held = 0
        for _, row in after.iterrows():
            held += 1
            hi, lo = float(row["high"]), float(row["low"])
            close = float(row["close"])

            if long:
                stop_hit = lo <= stop
                tp_hit = hi >= tp1
            else:
                stop_hit = hi >= stop
                tp_hit = lo <= tp1

            if stop_hit:
                rec.update(status="STOPPED", exit_price=stop, pnl_r=-1.0,
                           bars_held=held, closed_at=str(row["dt"]))
                break
            if tp_hit:
                reached = 1
                for idx, t in enumerate(targets):
                    if (long and hi >= t) or (not long and lo <= t):
                        reached = idx + 1
                rec.update(status="TARGET" if reached >= len(targets) else f"TP{reached}",
                           exit_price=targets[reached - 1], pnl_r=float(reached),
                           bars_held=held, closed_at=str(row["dt"]))
                break
        else:
            # Nothing resolved yet — check whether the last close is still
            # inside the trade range (open) or has drifted out.
            last = after.iloc[-1]
            close = float(last["close"])
            held = len(after)
            if long:
                if close <= stop:
                    rec.update(status="STOPPED", exit_price=close, pnl_r=-1.0,
                               bars_held=held, closed_at=str(last["dt"]))
                elif close >= tp3:
                    rec.update(status="TARGET", exit_price=close, pnl_r=float(len(targets)),
                               bars_held=held, closed_at=str(last["dt"]))
            else:
                if close >= stop:
                    rec.update(status="STOPPED", exit_price=close, pnl_r=-1.0,
                               bars_held=held, closed_at=str(last["dt"]))
                elif close <= tp3:
                    rec.update(status="TARGET", exit_price=close, pnl_r=float(len(targets)),
                               bars_held=held, closed_at=str(last["dt"]))
            if rec.get("status") == "OPEN":
                rec["bars_held"] = held
                continue
        resolved += 1
    return resolved


# ----------------------------------------------------------------------------
# reporting
# ----------------------------------------------------------------------------
def stats(ledger: dict) -> dict:
    closed = [r for r in ledger.values() if r.get("status") != "OPEN"]
    open_ = [r for r in ledger.values() if r.get("status") == "OPEN"]
    wins = [r for r in closed if r.get("pnl_r", 0) > 0]
    losses = [r for r in closed if r.get("pnl_r", 0) < 0]
    total_r = sum(r.get("pnl_r", 0) for r in closed)
    return {
        "total": len(ledger), "open": len(open_), "closed": len(closed),
        "wins": len(wins), "losses": len(losses),
        "win_rate": (len(wins) / len(closed) * 100) if closed else 0.0,
        "total_r": round(total_r, 2),
        "avg_r": round(total_r / len(closed), 3) if closed else 0.0,
        "expectancy_r": round(total_r / len(closed), 3) if closed else 0.0,
    }


if __name__ == "__main__":
    import sys
    led = load()
    if "--stats" in sys.argv:
        s = stats(led)
        for k, v in s.items():
            print(f"{k:14s} {v}")
    else:
        print(f"{len(led)} signals in ledger")
        for rec in list(led.values())[-10:]:
            print(f"  {rec['symbol']:14s} {rec['side']:5s} {rec['status']:8s} "
                  f"R={rec.get('pnl_r', 0):+.1f}  {rec.get('closed_at','')}")
