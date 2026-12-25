"""Static renderer turning K8s NetworkPolicy YAML + OpenTofu vars into OPA input JSON (no tofu/cluster required)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_PROD_NAMESPACES = ["prod", "production", "prod-data"]
DEFAULT_PROD_CIDRS = ["10.200.0.0/16", "10.201.0.0/16"]


def render_network_policy_input(
    network_policy_paths: list[Path],
    environment: str = "staging",
    production_namespaces: list[str] | None = None,
    production_cidrs: list[str] | None = None,
) -> dict[str, Any]:
    policies = []
    for p in network_policy_paths:
        docs = list(yaml.safe_load_all(p.read_text(encoding="utf-8")))
        for d in docs:
            if d and d.get("kind") == "NetworkPolicy":
                policies.append(d)
    return {
        "environment": environment,
        "network_policies": policies,
        "production_namespaces": production_namespaces or DEFAULT_PROD_NAMESPACES,
        "production_cidrs": production_cidrs or DEFAULT_PROD_CIDRS,
    }
