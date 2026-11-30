"""
Rebuild the dashboard from live futures data.
  python3 build_live.py              # all 522 pairs
  python3 build_live.py --min-vol 10000000
"""
import json, sys, time, urllib.request
from trend_engine import list_futures_symbols, analyse_many, to_json

MINVOL = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0
syms = list_futures_symbols(MINVOL)
print(f"universe {len(syms)} pairs (min vol ${MINVOL:,.0f})", flush=True)
t = time.time()
res, err = analyse_many(syms, workers=8, progress=lambda d, n: print(f"  {d}/{n}", flush=True))
print(f"scanned in {time.time()-t:.1f}s · ok {len(res)} · failed {len(err)}")

with urllib.request.urlopen("https://fapi.binance.com/fapi/v1/ticker/24hr", timeout=25) as r:
    tk = json.loads(r.read().decode())
vol = {t["symbol"]: float(t["quoteVolume"]) for t in tk}

out = []
for r in res:
    d = json.loads(to_json(r))
    d["vol"] = vol.get(d["htf"]["symbol"], 0.0)
    out.append(d)
json.dump(out, open("/workspace/.codebuddy/all_scan.json", "w"), indent=1, default=str)
print("saved scan json")
