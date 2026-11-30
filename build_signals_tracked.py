"""
Signal scan with a persistent ledger.

  python3 build_signals_tracked.py [min_vol] [account]

Wraps the normal scan and adds lifecycle tracking:
  * every newly triggered signal is written to the ledger
  * every previously triggered signal is re-checked against the candles that
    followed it, so cards resolve to STOPPED / TP1 / TARGET / EXPIRED
  * the output JSON carries the ledger status so the dashboard can show it

Output: .codebuddy/signals.json  (+ .codebuddy/signals_ledger.json)
"""
import json
import sys
import datetime
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from signal_engine import (build_signal, fetch_klines, to_signal_json,
                           ACCOUNT, RISK_PCT)
from trend_engine import list_futures_symbols
import signal_ledger as L

MINVOL = float(sys.argv[1]) if len(sys.argv) > 1 else 10_000_000
ACCOUNT_SZ = float(sys.argv[2]) if len(sys.argv) > 2 else ACCOUNT

syms = list_futures_symbols(MINVOL)
print(f"signal scan: {len(syms)} pairs (min vol ${MINVOL:,.0f})", flush=True)

# ---------------------------------------------------------------- scan
sigs, errs = [], []


def work(s):
    d1h = fetch_klines(s, "1h", 500)
    d15 = fetch_klines(s, "15m", 500)
    if len(d1h) < 210 or len(d15) < 210:
        raise ValueError("insufficient history")
    return build_signal(s, account=ACCOUNT_SZ, d1h=d1h, d15=d15)


with ThreadPoolExecutor(max_workers=8) as ex:
    futs = {ex.submit(work, s): s for s in syms}
    done = 0
    for f in as_completed(futs):
        s = futs[f]
        done += 1
        try:
            sigs.append(f.result())
        except Exception as e:
            errs.append({"symbol": s, "error": str(e)})
        if done % 25 == 0:
            print(f"  {done}/{len(syms)}", flush=True)

print(f"ok {len(sigs)} · failed {len(errs)}")

# ------------------------------------------------------- resolve ledger
ledger = L.load()

# candles for every symbol we need to re-check
need = {r["symbol"] for r in ledger.values() if r.get("status") == "OPEN"}
candles = {}
if need:
    def fetch15(s):
        return s, fetch_klines(s, "15m", 500)
    with ThreadPoolExecutor(max_workers=8) as ex:
        for s, df in ex.map(lambda x: fetch15(x), need):
            candles[s] = df
    resolved = L.resolve_open(ledger, candles)
    print(f"ledger: resolved {resolved} · still open "
          f"{len([r for r in ledger.values() if r.get('status')=='OPEN'])}")

# ------------------------------------------------- record new signals
new = 0
for s in sigs:
    if L.record_new(s, ledger):
        new += 1
print(f"ledger: recorded {new} new signal(s) · {len(ledger)} total")
L.save(ledger)

# ------------------------------------------------------- merge output
import urllib.request
with urllib.request.urlopen("https://fapi.binance.com/fapi/v1/ticker/24hr", timeout=25) as r:
    tk = json.loads(r.read().decode())
vol = {t["symbol"]: float(t["quoteVolume"]) for t in tk}

# index ledger by symbol for the most recent signal of each symbol
by_symbol = {}
for rec in ledger.values():
    s = rec["symbol"]
    if s not in by_symbol or rec["bar_time"] > by_symbol[s]["bar_time"]:
        by_symbol[s] = rec

rows = []
for s in sigs:
    d = to_signal_json(s)
    d["vol"] = vol.get(s.symbol, 0.0)
    rec = by_symbol.get(s.symbol)
    if rec:
        d["ledger_status"] = rec.get("status", "")
        d["ledger_pnl_r"] = rec.get("pnl_r", 0.0)
        d["ledger_exit"] = rec.get("exit_price", 0.0)
        d["ledger_bars"] = rec.get("bars_held", 0)
        d["ledger_closed_at"] = rec.get("closed_at", "")
        d["ledger_entry"] = rec.get("entry", 0.0)
        d["ledger_stop"] = rec.get("stop", 0.0)
        d["ledger_targets"] = rec.get("targets", [])
        # if the ledger says this entry is closed, the card must not read LIVE
        if rec.get("status") in ("STOPPED", "TARGET", "TP1", "TP2", "EXPIRED"):
            d["status"] = rec["status"]
            d["closed"] = True
            d["pnl_r"] = rec.get("pnl_r", 0.0)
            d["exit_price"] = rec.get("exit_price", 0.0)
            d["bars_held"] = rec.get("bars_held", 0)
            d["closed_at"] = rec.get("closed_at", "")
            # use the frozen entry/stop/targets from the ledger, not the
            # freshly recomputed ones — they describe the actual trade
            d["entry"] = rec.get("entry", d["entry"])
            d["stop"] = rec.get("stop", d["stop"])
            d["targets"] = rec.get("targets", d["targets"])
    else:
        d["ledger_status"] = ""
        d["closed"] = False
    rows.append(d)

json.dump(rows, open("/workspace/.codebuddy/signals.json", "w"), indent=1, default=str)

st = L.stats(ledger)
print(f"ledger stats: {st['closed']} closed · {st['open']} open · "
      f"win rate {st['win_rate']:.0f}% · total {st['total_r']:+.1f}R")

now = datetime.datetime.now(datetime.timezone.utc)
stamp = now.strftime("%Y-%m-%d %H:%M UTC")
json.dump({"stamp": stamp, "stats": st},
          open("/workspace/.codebuddy/signals_meta.json", "w"), indent=1, default=str)
print(f"saved .codebuddy/signals.json ({len(rows)} rows)")
