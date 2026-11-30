#!/usr/bin/env bash
# Refresh both dashboards against live Binance Futures data.
#   ./refresh.sh              # trend filter (all pairs) + signals ($10M+ pairs)
#   ./refresh.sh 50000000     # raise the signal universe volume floor
#   ./refresh.sh 50000000 --desktop-only   # skip the mobile builds
#   ./refresh.sh 50000000 --publish        # also push to GitHub Pages
set -e
cd "$(dirname "$0")"
VOL="${1:-10000000}"
MODE="${2:-all}"

echo "→ [1/2] trend filter scan (all perpetuals)…"
python3 build_live.py
python3 build_all.py

echo "→ [2/2] signal scan (min vol \$$VOL)…"
python3 build_signals_tracked.py "$VOL"

if [ "$MODE" != "--desktop-only" ]; then
  echo "→ [3/4] mobile dashboards…"
  python3 build_trend_mobile.py
  python3 build_signals_mobile.py

  echo "→ [4/4] mobile launcher…"
  cp index_mobile.html index.html
fi

if [ "$MODE" = "--publish" ] || [ "$MODE" = "all" ]; then
  echo "→ publishing to GitHub Pages…"
  mkdir -p docs
  cp index_mobile.html   docs/index.html
  cp signals_mobile.html docs/signals_mobile.html
  cp trend_mobile.html   docs/trend_mobile.html
  cp crypto_trend_filter_all.html  docs/crypto_trend_filter_all.html
  cp signal_engine_dashboard.html  docs/signal_engine_dashboard.html
  if git diff --quiet -- docs/ 2>/dev/null; then
    echo "   docs/ unchanged — nothing to publish"
  else
    git add docs/ .gitignore
    git commit -q -m "Refresh dashboard snapshots ($(date -u +%Y-%m-%d\ %H:%M\ UTC))" || true
    git push -q
    echo "   pushed — GitHub Pages rebuilds in ~1 min"
  fi
fi

echo
echo "→ done"
echo "   crypto_trend_filter_all.html   (trend filter, desktop, all pairs)"
echo "   signal_engine_dashboard.html   (entries, stops, targets, sizing)"
if [ "$MODE" != "--desktop-only" ]; then
  echo "   index.html                     (mobile launcher)"
  echo "   trend_mobile.html              (trend filter, mobile)"
  echo "   signals_mobile.html            (signals, mobile)"
fi
echo
echo "   phone link: https://malikgojra85-lab.github.io/crypto-trend-filter/"
