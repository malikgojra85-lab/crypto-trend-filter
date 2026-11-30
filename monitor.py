#!/usr/bin/env python3
"""
Live crypto trend filter monitor — refreshes on an interval.

  python3 monitor.py                      # default: top 40 futures by 24h volume
  python3 monitor.py --all                # every Binance USDT perpetual
  python3 monitor.py --min-vol 10000000   # only pairs with $10M+ 24h turnover
  python3 monitor.py BTCUSDT ETHUSDT      # specific symbols
  python3 monitor.py --interval 15        # refresh every 15s
  python3 monitor.py --json               # machine-readable
  python3 monitor.py --sort score|vol|signal
"""
import argparse, json, sys, time
from datetime import datetime, timezone

from trend_engine import analyse, analyse_many, list_futures_symbols, to_json

DEFAULT = ["BTCUSDT","ETHUSDT","SOLUSDT","BNBUSDT","XRPUSDT","DOGEUSDT","ADAUSDT","AVAXUSDT",
           "LINKUSDT","SUIUSDT","TONUSDT","NEARUSDT","TRXUSDT","LTCUSDT","BCHUSDT","XLMUSDT",
           "ETCUSDT","ATOMUSDT","UNIUSDT","FILUSDT","APTUSDT","ARBUSDT","OPUSDT","INJUSDT",
           "SEIUSDT","TIAUSDT","WLDUSDT","PEPEUSDT","SHIBUSDT","LUNAUSDT","ENAUSDT","ONDOUSDT",
           "FETUSDT","RENDERUSDT","TAOUSDT","JUPUSDT","PYTHUSDT","AAVEUSDT","UNIUSDT","NEIROUSDT"]

C = {"BULLISH": "\033[92m", "BEARISH": "\033[91m", "SIDEWAYS": "\033[93m"}
BOLD, DIM, RESET = "\033[1m", "\033[2m", "\033[0m"


def bar(score, width=14):
    half = width // 2
    n = min(int(round(abs(score) / 100 * half)), half)
    if score >= 0:
        return " " * half + "█" * n + " " * (half - n)
    return " " * (half - n) + "█" * n + " " * half


def fmt_vol(v):
    if v >= 1e9: return f"${v/1e9:.1f}B"
    if v >= 1e6: return f"${v/1e6:.1f}M"
    if v >= 1e3: return f"${v/1e3:.0f}K"
    return f"${v:.0f}"


def get_universe(args):
    """Resolve which symbols to scan + their 24h volumes."""
    import urllib.request
    if args.symbols:
        syms = [s.upper() for s in args.symbols]
    else:
        syms = list_futures_symbols()
        if args.all:
            pass
        else:
            # default: top N most liquid
            with urllib.request.urlopen("https://fapi.binance.com/fapi/v1/ticker/24hr", timeout=25) as r:
                tk = json.loads(r.read().decode())
            vol = {t["symbol"]: float(t["quoteVolume"]) for t in tk}
            syms = sorted(syms, key=lambda s: -vol.get(s, 0))[:args.limit]
    with urllib.request.urlopen("https://fapi.binance.com/fapi/v1/ticker/24hr", timeout=25) as r:
        tk = json.loads(r.read().decode())
    vol = {t["symbol"]: float(t["quoteVolume"]) for t in tk}
    if args.min_vol > 0:
        syms = [s for s in syms if vol.get(s, 0) >= args.min_vol]
    return syms, vol


def render(rows, vol):
    W = 66
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    print(f"\n{BOLD}═══ CRYPTO TREND FILTER ENGINE {RESET}{DIM}· Binance USDT Perpetuals · {ts}{RESET}")
    print(f"{DIM}{'─'*W}{RESET}")
    print(f"{BOLD}{'SYMBOL':<11}{'1H':<10}{'SCORE':>7}  {'1H BAR':<15}{'15M':<10}{'SCORE':>7}{'VOL24H':>10}{RESET}")
    print(f"{DIM}{'─'*W}{RESET}")
    for r in rows:
        h, l = r["htf"], r["ltf"]
        s = h["symbol"]
        print(f"{BOLD}{s.replace('USDT',''):<11}{RESET}"
              f"{C[h['state']]}{h['state']:<10}{RESET}{h['score']:>+7.1f}  "
              f"{C[h['state']]}{bar(h['score'])}{RESET}  "
              f"{C[l['state']]}{l['state']:<10}{RESET}{l['score']:>+7.1f}"
              f"{DIM}{fmt_vol(vol.get(s,0)):>10}{RESET}")
    print(f"{DIM}{'─'*W}{RESET}")
    for r in rows:
        h, l = r["htf"], r["ltf"]
        v = r["confluence"]["verdict"]
        tone = "\033[92m" if "LONG" in v else "\033[91m" if "SHORT" in v else "\033[93m"
        print(f"  {BOLD}{h['symbol'].replace('USDT',''):<11}{RESET}{tone}{v:<34}{RESET}"
              f"{DIM}ADX {h['adx']:>4.0f}/{l['adx']:>3.0f}  CHOP {h['chop']:>4.0f}/{l['chop']:>3.0f}{RESET}")
    from collections import Counter
    n = Counter(r["htf"]["state"] for r in rows)
    al = sum(1 for r in rows if r["htf"]["state"]=="BULLISH" and r["ltf"]["state"]=="BULLISH")
    as_ = sum(1 for r in rows if r["htf"]["state"]=="BEARISH" and r["ltf"]["state"]=="BEARISH")
    print(f"{DIM}{'─'*W}{RESET}")
    print(f"1H: {C['BULLISH']}{n['BULLISH']} bull{RESET}{DIM} · {RESET}"
          f"{C['BEARISH']}{n['BEARISH']} bear{RESET}{DIM} · {RESET}"
          f"{C['SIDEWAYS']}{n['SIDEWAYS']} sideways{RESET}   "
          f"{BOLD}aligned: {C['BULLISH']}{al} long{RESET} / {C['BEARISH']}{as_} short{RESET}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symbols", nargs="*", default=[])
    ap.add_argument("--interval", type=int, default=60)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--all", action="store_true", help="every USDT perpetual")
    ap.add_argument("--limit", type=int, default=40, help="top N by volume (default mode)")
    ap.add_argument("--min-vol", type=float, default=0.0, help="min 24h quote volume")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    syms, vol = get_universe(a)
    if not syms:
        print("no symbols matched"); return

    while True:
        if len(syms) <= 3 and a.symbols:
            rows, errs = [], []
            for s in syms:
                try: rows.append(json.loads(to_json(analyse(s))))
                except Exception as e: errs.append(f"{s}: {e}")
            errs = [{"error": e} for e in errs]
        else:
            res, errs = analyse_many(syms, workers=a.workers)
            rows = [json.loads(to_json(r)) for r in res]

        if a.json:
            print(json.dumps({"rows": rows, "errors": errs}, indent=1, default=str), flush=True)
        else:
            render(rows, vol)
            for e in errs:
                print(f"{C['BEARISH']}error{RESET} {e}")
        if a.once:
            return
        print(f"{DIM}refreshing in {a.interval}s · Ctrl-C to stop{RESET}", flush=True)
        try:
            time.sleep(a.interval)
        except KeyboardInterrupt:
            print("\nstopped"); return


if __name__ == "__main__":
    main()
