#!/usr/bin/env bash
# Refresh both dashboards against live Binance Futures data.
#   ./refresh.sh              # trend filter (all pairs) + signals ($10M+ pairs)
#   ./refresh.sh 50000000     # raise the signal universe volume floor
set -e
cd "$(dirname "$0")"
VOL="${1:-10000000}"

echo "→ [1/2] trend filter scan (all perpetuals)…"
python3 build_live.py
python3 build_all.py

echo "→ [2/2] signal scan (min vol \$$VOL)…"
python3 build_signals.py "$VOL"

echo
echo "→ done"
echo "   crypto_trend_filter_all.html   (trend filter, all pairs)"
echo "   signal_engine_dashboard.html   (entries, stops, targets, sizing)"
