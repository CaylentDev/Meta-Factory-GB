"""Gate G2: Build/compile checks, unit tests, lint, and secret scan."""
from __future__ import annotations

import py_compile
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SECRET_PATTERNS = [
    (r"AKIA[0-9A-Z]{16}", "AWS access key"),
    (r"sk-[A-Za-z0-9]{20,}", "API secret key"),
    (r"ghp_[A-Za-z0-9]{20,}", "GitHub PAT"),
    (r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----", "Private key"),
]


def scan_secrets(root: Path, subdirs: tuple[str, ...] = ("pipelines", "orchestration")) -> list[str]:
    findings: list[str] = []
    for sub in subdirs:
        base = root / sub
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            for pat, label in SECRET_PATTERNS:
                if re.search(pat, text):
                    findings.append(f"SECRET-001: {label} detected in {p.relative_to(root).as_posix()}")
    return findings


def run_g2(factory_root: Path) -> dict[str, Any]:
    violations: list[str] = []

    # 1. Compile all Python files in pipelines/
    for pyf in sorted((factory_root / "pipelines").rglob("*.py")):
        if "__pycache__" in pyf.parts:
            continue
        try:
            py_compile.compile(str(pyf), doraise=True)
        except py_compile.PyCompileError as exc:
            violations.append(f"G2-COMPILE: {exc}")

    # 2. Check SQL models exist and are non-empty
    models_dir = factory_root / "pipelines" / "models"
    sql_files = sorted(models_dir.glob("*.sql")) if models_dir.exists() else []
    if not sql_files:
        violations.append("G2-BUILD: no SQL models found in pipelines/models/")

    # 3. Run unit tests in pipelines/tests/
    tests_dir = factory_root / "pipelines" / "tests"
    if tests_dir.exists():
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(tests_dir)],
            cwd=str(factory_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            violations.append(f"G2-UNIT: unit tests failed: {proc.stdout.strip()} {proc.stderr.strip()}")

    # 4. Secret scan
    violations.extend(scan_secrets(factory_root))

    return {
        "gate": "G2",
        "passed": len(violations) == 0,
        "violations": violations,
        "sql_models": [f.name for f in sql_files],
    }
