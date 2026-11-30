#!/usr/bin/env python3
"""
Live signal monitor — entry, stop, targets and position size.

  python3 signal_monitor.py                        # top 40 by volume, 60s refresh
  python3 signal_monitor.py --all                  # every USDT perpetual
  python3 signal_monitor.py --min-vol 10000000     # $10M+ 24h turnover
  python3 signal_monitor.py --only-live            # only triggered signals
  python3 signal_monitor.py --account 25000 --risk 1.5
  python3 signal_monitor.py --json
"""
import argparse, json, sys, time
from datetime import datetime, timezone

from signal_engine import scan_signals, to_signal_json
from trend_engine import list_futures_symbols

C = {"LONG": "\033[92m", "SHORT": "\033[91m", "NONE": "\033[2m"}
BOLD, DIM, RESET = "\033[1m", "\033[2m", "\033[0m"


def fmt_px(p):
    if p >= 1000: return f"{p:,.2f}"
    if p >= 1: return f"{p:,.4f}"
    if p >= 0.01: return f"{p:.5f}"
    return f"{p:.7f}"


def render(sigs, vol, account, risk_pct):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    print(f"\n{BOLD}═══ SIGNAL ENGINE {RESET}{DIM}· Binance USDT Perpetuals · {ts}{RESET}")
    print(f"{DIM}{'─'*94}{RESET}")

    live = [s for s in sigs if s.state == "TRIGGERED"]
    armed = [s for s in sigs if s.state == "ARMED"]

    if live:
        print(f"{BOLD}{'LIVE SIGNALS'}{RESET} {DIM}({len(live)}){RESET}")
        print(f"{BOLD}{'SYMBOL':<12}{'SIDE':<7}{'TRIG':<10}{'GR':<4}{'ENTRY':>13}{'STOP':>13}"
              f"{'TP1':>13}{'TP2':>13}{'RISK%':>7}{'R:R':>6}{'SIZE':>13}{'VOL24H':>10}{RESET}")
        print(f"{DIM}{'─'*94}{RESET}")
        for s in live:
            col = C[s.side]
            print(f"{BOLD}{s.symbol.replace('USDT',''):<12}{RESET}{col}{s.side:<7}{RESET}"
                  f"{DIM}{s.trigger:<10}{RESET}{s.grade:<4}"
                  f"{fmt_px(s.entry):>13}{fmt_px(s.stop):>13}{fmt_px(s.targets[0]):>13}"
                  f"{fmt_px(s.targets[1]):>13}"
                  f"{s.risk_pct:>6.2f}%{s.rr_final:>6.1f}"
                  f"{s.size_qty:>13,.4f}"
                  f"{DIM}{('$' + format(vol.get(s.symbol,0)/1e6, '.1f') + 'M'):>10}{RESET}")
    else:
        print(f"{DIM}no live signals right now{RESET}")

    if armed:
        print(f"\n{BOLD}ARMED {RESET}{DIM}({len(armed)} — 1H trending, awaiting 15M trigger){RESET}")
        top = armed[:12]
        for s in top:
            print(f"  {BOLD}{s.symbol.replace('USDT',''):<12}{RESET}{C[s.side]}{s.side:<7}{RESET}"
                  f"{DIM}1H {s.htf_state[:4].lower()} {s.htf_score:+.0f} · 15M {s.ltf_state[:4].lower()} "
                  f"{s.ltf_score:+.0f} · ATR {s.atr_pct:.2f}%{RESET}")
        if len(armed) > len(top):
            print(f"  {DIM}… and {len(armed)-len(top)} more{RESET}")

    print(f"{DIM}{'─'*94}{RESET}")
    tr = sum(s.risk_amount for s in live)
    longs = sum(1 for s in live if s.side == "LONG")
    shorts = sum(1 for s in live if s.side == "SHORT")
    print(f"{BOLD}live {len(live)}{RESET}{DIM} · {RESET}{C['LONG']}{longs} long{RESET}{DIM} · {RESET}"
          f"{C['SHORT']}{shorts} short{RESET}   {DIM}total risk if all stop out: {RESET}"
          f"{BOLD}${tr:,.0f}{RESET} {DIM}({tr/account*100:.1f}% of account){RESET}")
    print(f"{DIM}account ${account:,.0f} · risk {risk_pct}% per trade{RESET}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=60)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--limit", type=int, default=40, help="top N by volume")
    ap.add_argument("--min-vol", type=float, default=10_000_000)
    ap.add_argument("--account", type=float, default=10_000.0)
    ap.add_argument("--risk", type=float, default=1.0, help="%% of account risked per trade")
    ap.add_argument("--stop-atr", type=float, default=1.5, help="stop distance in 15M ATR")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only-live", action="store_true")
    a = ap.parse_args()

    import urllib.request
    with urllib.request.urlopen("https://fapi.binance.com/fapi/v1/ticker/24hr", timeout=25) as r:
        tk = json.loads(r.read().decode())
    vol = {t["symbol"]: float(t["quoteVolume"]) for t in tk}

    syms = list_futures_symbols()
    if not a.all:
        syms = sorted(syms, key=lambda s: -vol.get(s, 0))[:a.limit]
    syms = [s for s in syms if vol.get(s, 0) >= a.min_vol]

    while True:
        sigs, errs = scan_signals(syms, account=a.account, risk_pct=a.risk,
                                  k_stop=a.stop_atr, workers=a.workers)
        if a.only_live:
            sigs = [s for s in sigs if s.state == "TRIGGERED"]
        if a.json:
            print(json.dumps({"signals": [to_signal_json(s) for s in sigs],
                              "errors": errs}, indent=1, default=str), flush=True)
        else:
            render(sigs, vol, a.account, a.risk)
            for e in errs:
                print(f"{C['SHORT']}error{RESET} {e}")
        if a.once:
            return
        print(f"{DIM}refreshing in {a.interval}s · Ctrl-C to stop{RESET}", flush=True)
        try:
            time.sleep(a.interval)
        except KeyboardInterrupt:
            print("\nstopped"); return


if __name__ == "__main__":
    main()
