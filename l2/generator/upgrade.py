"""L2 Copier Day-2 Upgrade Controller (copier update dry-run + apply + preservation/conflict checks)."""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

from generator.stamp import get_copier_bin


def _snapshot_hashes(root: Path, subdirs: tuple[str, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    for sub in subdirs:
        p = root / sub
        if p.is_file():
            out[sub] = hashlib.sha256(p.read_bytes()).hexdigest()
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and ".git" not in f.parts and "__pycache__" not in f.parts:
                    out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def run_copier_update(
    factory_dir: Path,
    target_ref: str,
    dry_run: bool = False,
    extra_data: dict[str, str] | None = None,
    copier_bin: str | Path | None = None,
) -> dict[str, Any]:
    copier_exe = get_copier_bin(copier_bin)

    l1_owned = ("pipelines", "orchestration", "intent", "REVIEW.local.md")
    locked = ("contracts", "evals")

    before_l1 = _snapshot_hashes(factory_dir, l1_owned)
    before_locked = _snapshot_hashes(factory_dir, locked)
    before_all = _snapshot_hashes(factory_dir, (".",))

    cmd = [
        str(copier_exe),
        "update",
        "--defaults",
        "--trust",
        "--skip-answered",
        "--vcs-ref", target_ref,
        "--conflict", "inline",
    ]
    if dry_run:
        cmd.append("--pretend")
    for k, v in (extra_data or {}).items():
        cmd.extend(["-d", f"{k}={v}"])
    cmd.append(str(factory_dir))

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)

    after_l1 = _snapshot_hashes(factory_dir, l1_owned)
    after_locked = _snapshot_hashes(factory_dir, locked)
    after_all = _snapshot_hashes(factory_dir, (".",))

    # Detect conflict markers (<<<<<<< / ======= / >>>>>>>) in any file
    conflicts: list[str] = []
    for p in sorted(factory_dir.rglob("*")):
        if p.is_file() and ".git" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "<<<<<<< " in txt and ">>>>>>> " in txt:
                conflicts.append(p.relative_to(factory_dir).as_posix())

    l1_lost = [k for k in before_l1 if k not in after_l1]
    locked_changed = [k for k, h in before_locked.items() if after_locked.get(k) != h] + [
        k for k in after_locked if k not in before_locked
    ]

    return {
        "returncode": proc.returncode,
        "dry_run": dry_run,
        "target_ref": target_ref,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "files_changed_on_disk": before_all != after_all,
        "l1_files_lost": l1_lost,
        "locked_files_changed": locked_changed,
        "conflicts": conflicts,
        "passed": (proc.returncode == 0) and (len(conflicts) == 0) and (len(l1_lost) == 0) and (len(locked_changed) == 0),
    }
