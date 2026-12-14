#!/bin/bash
# Kører én papir-tick hvert 60. sekund. Ingen børs, ingen rigtige ordrer.
# Stop med Ctrl+C. Hvis .venv mangler, kør ./setup.sh først.
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  echo "Mangler .venv. Kør ./setup.sh først." >&2
  exit 1
fi
while true; do
  .venv/bin/python bot.py tick >> loop.log 2>&1
  sleep 60
done
