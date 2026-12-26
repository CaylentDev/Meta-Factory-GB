#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -x "./tools/bin/opa" ]; then
  echo "FAIL-CLOSED: ./tools/bin/opa is missing or not executable" >&2
  exit 1
fi

./tools/bin/opa check --strict policy-sim/rego/
./.venv/bin/python phase4/tests/run_phase4_suite.py
