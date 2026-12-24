"""Fail-closed OPA CLI wrapper using the real static opa binary."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OPA_BIN = ROOT / "tools" / "bin" / "opa"
REGO_DIR = ROOT / "policy-sim" / "rego"


class OpaUnavailableError(RuntimeError):
    """Raised when the OPA binary is missing or fails to execute (fail-closed)."""


def get_opa_bin(opa_bin: str | Path | None = None) -> Path:
    env_override = os.environ.get("META_FACTORY_OPA_BIN")
    candidate = Path(opa_bin) if opa_bin is not None else Path(env_override) if env_override else DEFAULT_OPA_BIN
    if not candidate.exists() or not os.access(candidate, os.X_OK):
        raise OpaUnavailableError(f"FAIL-CLOSED: OPA binary not found or not executable at {candidate}")
    return candidate


def opa_version(opa_bin: str | Path | None = None) -> str:
    bin_path = get_opa_bin(opa_bin)
    proc = subprocess.run([str(bin_path), "version"], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise OpaUnavailableError(f"FAIL-CLOSED: opa version failed: {proc.stderr.strip()}")
    for line in proc.stdout.splitlines():
        if line.startswith("Version:"):
            return line.split(":", 1)[1].strip()
    return proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else "unknown"


def opa_eval(query: str, input_data: dict[str, Any], opa_bin: str | Path | None = None) -> Any:
    """Evaluate a Rego query against policy-sim/rego with JSON input. Fails closed."""
    bin_path = get_opa_bin(opa_bin)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump(input_data, tf)
        input_path = tf.name
    try:
        cmd = [
            str(bin_path),
            "eval",
            "--format", "json",
            "--data", str(REGO_DIR),
            "--input", input_path,
            query,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise OpaUnavailableError(f"FAIL-CLOSED: opa eval error: {proc.stderr.strip()}")
        payload = json.loads(proc.stdout)
        results = payload.get("result", [])
        if not results:
            return None
        return results[0]["expressions"][0]["value"]
    finally:
        try:
            os.unlink(input_path)
        except OSError:
            pass
