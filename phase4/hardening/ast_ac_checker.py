"""Python AST-based acceptance-criterion (AC-NN -> test_acNN) mapper without executing untrusted code."""
from __future__ import annotations

import ast
import re
from typing import Any

AC_FUNC_RE = re.compile(r"^test_ac(\d{2})(?:_|$)")


def extract_ac_tests_from_source(source: str, rel_path: str) -> tuple[dict[str, list[str]], list[str]]:
    """Parse Python source with ast.parse (never exec/import) and return AC-NN -> test node IDs."""
    mapped: dict[str, list[str]] = {}
    errors: list[str] = []
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError as exc:
        errors.append(f"AST-AC-001: syntax error in {rel_path}: {exc.msg} (line {exc.lineno})")
        return mapped, errors

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            m = AC_FUNC_RE.match(node.name)
            if m:
                ac_id = f"AC-{m.group(1)}"
                mapped.setdefault(ac_id, []).append(f"{rel_path}::{node.name}")
    return mapped, errors


def verify_ac_coverage(required_acs: list[str], test_files: dict[str, str]) -> dict[str, Any]:
    """Verify every required AC-NN maps to at least one real test_acNN function."""
    all_mapped: dict[str, list[str]] = {}
    syntax_errors: list[str] = []
    for rel_path, src in sorted(test_files.items()):
        file_map, errs = extract_ac_tests_from_source(src, rel_path)
        syntax_errors.extend(errs)
        for ac_id, funcs in file_map.items():
            all_mapped.setdefault(ac_id, []).extend(sorted(funcs))

    missing = sorted(ac for ac in required_acs if ac not in all_mapped)
    violations = list(syntax_errors) + [f"AST-AC-002: acceptance criterion '{ac}' has no test_acNN function" for ac in missing]
    return {
        "passed": len(violations) == 0,
        "mapped": all_mapped,
        "missing_acs": missing,
        "syntax_errors": syntax_errors,
        "violations": violations,
    }
