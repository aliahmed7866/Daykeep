#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -z "${PREFIX:-}" || "$PREFIX" != *com.termux* ]]; then
  printf 'This service installer is for Termux. Use scripts/start.sh on a PC.\n' >&2
  exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
  printf 'Run bash scripts/install.sh first.\n' >&2
  exit 1
fi
pkg install -y termux-services
python3 - <<'PY'
from pathlib import Path
import os, shlex
root = Path.cwd()
service = Path(os.environ['PREFIX']) / 'var/service/daykeep'
service.mkdir(parents=True, exist_ok=True)
(service / 'log').mkdir(exist_ok=True)
logs = Path.home() / '.local/state/daykeep/log'
logs.mkdir(parents=True, exist_ok=True)
run = service / 'run'
run.write_text('#!' + os.environ['PREFIX'] + '/bin/sh\nexec 2>&1\ncd ' + shlex.quote(str(root)) + '\nexec ' + shlex.quote(str(root / '.venv/bin/python')) + ' -m daykeep --host 127.0.0.1 --port 8096\n')
run.chmod(0o700)
logrun = service / 'log/run'
logrun.write_text('#!' + os.environ['PREFIX'] + '/bin/sh\nexec svlogd -tt ' + shlex.quote(str(logs)) + '\n')
logrun.chmod(0o700)
print('Service installed:', service)
PY
export SVDIR="$PREFIX/var/service"
if [[ -f "$PREFIX/etc/profile.d/start-services.sh" ]]; then
  source "$PREFIX/etc/profile.d/start-services.sh"
fi
sv-enable daykeep
sv up daykeep
printf '\nDaykeep service enabled. Open http://127.0.0.1:8096\nStop: sv down daykeep\nStart: sv up daykeep\nStatus: sv status daykeep\n'
