#!/usr/bin/env bash
# Installs what is missing, builds the data, and starts the app at http://127.0.0.1:8410
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))' 2>/dev/null; then
      python="$candidate"; break
    fi
  done
  [ -n "${python:-}" ] || { echo "Python 3.10 to 3.13 is needed."; exit 1; }
  "$python" -m venv .venv
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
  echo "Installing packages (about a minute the first time)"
  .venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt
  cp requirements.txt .venv/installed.txt
fi

.venv/bin/python -m generator.generate
(cd warehouse && ../.venv/bin/dbt --quiet build --profiles-dir .)
[ "${1:-}" = "--build-only" ] && exit 0

echo "Open http://127.0.0.1:${PORT:-8410}"
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8410}" --log-level warning
