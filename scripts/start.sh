#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  printf 'Run bash scripts/install.sh first.\n' >&2
  exit 1
fi
exec .venv/bin/python -m daykeep --host "${DAYKEEP_HOST:-127.0.0.1}" --port "${DAYKEEP_PORT:-8096}"
