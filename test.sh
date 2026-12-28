#!/usr/bin/env bash
# Rebuilds the data (which runs every dbt test), then runs the Python tests and the evaluation.
set -euo pipefail
cd "$(dirname "$0")"
./start.sh --build-only
.venv/bin/python -m pytest -q
.venv/bin/python -m evals.run
.venv/bin/python -m evals.run --set heldout
