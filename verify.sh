#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ ! -x "./tools/bin/opa" ]; then
  echo "FAIL-CLOSED: ./tools/bin/opa is missing or not executable" >&2
  exit 1
fi

if [ ! -x "./.venv/bin/python" ]; then
  echo "FAIL-CLOSED: ./.venv/bin/python is missing" >&2
  exit 1
fi

./tools/bin/opa check --strict policy-sim/rego/
./.venv/bin/python tests/run_phase0_suite.py
