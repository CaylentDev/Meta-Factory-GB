#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ ! -x "./tools/bin/opa" ]; then
  echo "FAIL-CLOSED: ./tools/bin/opa is missing or not executable" >&2
  exit 1
fi

if [ ! -x "./.venv/bin/python" ] || [ ! -x "./.venv/bin/copier" ]; then
  echo "FAIL-CLOSED: .venv python or copier missing" >&2
  exit 1
fi

echo "=== [1/7] OPA Strict Check (all Rego v1 modules) ==="
REGO_COUNT="$(ls policy-sim/rego/*.rego | wc -l | tr -d ' ')"
./tools/bin/opa check --strict policy-sim/rego/
echo "OPA strict check PASSED: ${REGO_COUNT} Rego v1 modules"

echo "=== [2/7] Phase 0 Verification ==="
./verify.sh

echo "=== [3/7] Phase 1 Verification ==="
./phase1/verify-phase1.sh

echo "=== [4/7] Phase 2 Verification ==="
./phase2/verify-phase2.sh

echo "=== [5/7] Phase 3 Verification ==="
./phase3/verify-phase3.sh

echo "=== [6/7] Phase 4 Verification ==="
./phase4/verify-phase4.sh

echo "=== [7/7] Pytest Suite (0 skipped enforced) ==="
./.venv/bin/pytest --junitxml=/tmp/mf-pytest.xml

./.venv/bin/python - <<'PY'
import json, subprocess, sys, xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

root = Path(".")
p0 = json.loads((root / "reports/verify-report.json").read_text(encoding="utf-8"))
p1 = json.loads((root / "reports/verify-phase1-report.json").read_text(encoding="utf-8"))
p2 = json.loads((root / "reports/verify-phase2-report.json").read_text(encoding="utf-8"))
p3 = json.loads((root / "reports/verify-phase3-report.json").read_text(encoding="utf-8"))
p4 = json.loads((root / "reports/verify-phase4-report.json").read_text(encoding="utf-8"))

suite = ET.parse("/tmp/mf-pytest.xml").getroot().find("testsuite")
pt_tests = int(suite.attrib.get("tests", "0"))
pt_failures = int(suite.attrib.get("failures", "0"))
pt_errors = int(suite.attrib.get("errors", "0"))
pt_skipped = int(suite.attrib.get("skipped", "0"))

if pt_tests == 0 or pt_failures > 0 or pt_errors > 0 or pt_skipped > 0:
    print(f"FAIL: pytest tests={pt_tests} failures={pt_failures} errors={pt_errors} skipped={pt_skipped}", file=sys.stderr)
    sys.exit(1)

rego_count = len(list((root / "policy-sim/rego").glob("*.rego")))
phases = {
    "phase0": p0["summary"],
    "phase1": p1["summary"],
    "phase2": p2["summary"],
    "phase3": p3["summary"],
    "phase4": p4["summary"],
}
total_passed = sum(v["passed"] for v in phases.values())
total_checks = sum(v["total"] for v in phases.values())
total_failed = sum(v["failed"] for v in phases.values())

try:
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
except Exception:
    commit = "uncommitted-local"

report = {
    "schema": "metafactory/verify-all-report/v1",
    "generated_at": datetime.now().astimezone().isoformat(),
    "git_commit": commit,
    "rego_module_count": rego_count,
    "phases": phases,
    "pytest": {"tests": pt_tests, "failures": pt_failures, "errors": pt_errors, "skipped": pt_skipped},
    "totals": {"passed": total_passed, "failed": total_failed, "total": total_checks},
    "exit_code": 0 if total_failed == 0 else 1,
}
(root / "reports/verify-all-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(
    f"ALL PHASES VERIFIED: {total_passed}/{total_checks} PASS "
    f"(P0={phases['phase0']['passed']}/{phases['phase0']['total']}, "
    f"P1={phases['phase1']['passed']}/{phases['phase1']['total']}, "
    f"P2={phases['phase2']['passed']}/{phases['phase2']['total']}, "
    f"P3={phases['phase3']['passed']}/{phases['phase3']['total']}, "
    f"P4={phases['phase4']['passed']}/{phases['phase4']['total']}) | "
    f"pytest={pt_tests} passed, {pt_skipped} skipped | Rego={rego_count}/15 strict PASS"
)
sys.exit(report["exit_code"])
PY
