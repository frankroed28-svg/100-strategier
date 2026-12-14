#!/bin/bash
# Opretter .venv og installerer requirements. Kør denne før run-loop.sh.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
echo "Klar. Prøv: .venv/bin/python bot.py tick --dry"
echo "Løkke: ./run-loop.sh"
