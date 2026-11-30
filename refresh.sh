#!/usr/bin/env bash
# Refresh the dashboard against live Binance Futures data.
set -e
cd "$(dirname "$0")"
echo "→ scanning live futures…"
python3 build_live.py "$@"
python3 build_all.py
echo "→ done: crypto_trend_filter_all.html updated"
