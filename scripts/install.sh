#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -n "${PREFIX:-}" && "$PREFIX" == *com.termux* ]]; then
  pkg install -y python git rust clang make openssl libffi
fi
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
printf '\nDaykeep is installed. Start it with:\n  bash scripts/start.sh\n\nOpen http://127.0.0.1:8096 and create your local password.\n'
