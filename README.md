# Meta-Factory-GB

A cloud-agnostic **L2 Meta-Factory** that stamps out, upgrades, governs, and verifies autonomous **L1 child software factories** for data pipelines and AI/ML workflows, built to the [Anthropic AI-native SDLC](https://www.anthropic.com/) and the **Meta-Factory Reference Architecture v1.0**.

**Status: Phases 0–4 Complete (98/98 verification checks PASS, 15/15 strict Rego v1 modules, 0 skipped).**

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    L2 Meta-Factory (Platform Control Plane)             │
│  Copier Blueprints (v1.3–v1.5) · 15 OPA Rego v1 Policies · SBOM + SLSA  │
│  Tiered Fast/Full (5×3) Evals · 4-Ring Canary Rollout · Drift Scanner   │
│  Contract C Feedback · 7 Fleet Metrics · Cost Controls · Evidence Packs │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ copier copy / copier update / recopy
          ┌─────────────────────────┼─────────────────────────┐
          ▼                         ▼                         ▼
┌───────────────────┐     ┌───────────────────┐     ┌───────────────────┐
│   batch-elt /     │     │    streaming /    │     │   ml-training     │
│   rag-agent (L1)  │     │ feature-pipeline  │     │   Child Factory   │
└─────────┬─────────┘     └─────────┬─────────┘     └─────────┬─────────┘
          └─────────────────────────┼─────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  L1 Autonomous SDLC Loop:                                               │
│  Human G0 Spec Approval → Test Author (evals/ & contracts/ locked)      │
│  → Plan + G1a/G1b → Build + G2/G3/G4 → Autonomous Staging Deploy + G5  │
│  → Single Human Merge & Production Release Gate + Calendar Maintain     │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Phase Map (Phases 0–4)

| Phase | Scope | Verification Script | Checks |
|---|---|---|---|
| **Phase 0** | Golden `batch-elt` child factory: G0–G5 gates, Test-Author lock, OPA classification ceiling, protected paths, human merge & prod release gate, DuckDB pipeline & evals | `./verify.sh` | **19/19** |
| **Phase 1** | L2 Copier blueprint (`l2/blueprint/`), `batch-elt` + `rag-agent` stamping, `copier update`, CycloneDX SBOM, SLSA provenance, SHA-pinned workflows, NetworkPolicy & ZDR gateway policies | `./phase1/verify-phase1.sh` | **21/21** |
| **Phase 2** | Tiered Fast & Full (`pass@3`) reference-factory evals, policy-owned budget caps, 4-ring canary rollout + auto-rollback, fleet drift scanner, deterministic Contract C upward feedback | `./phase2/verify-phase2.sh` | **19/19** |
| **Phase 3** | Multi-domain scaling: all **5 v1.0 profiles** live (`streaming`, `feature-pipeline`, `ml-training` + `batch-elt`, `rag-agent`), 5×3 Full-tier matrix, 7 fleet metrics, OPA cost controls, SHA-256 compliance evidence packs, Backstage `catalog-info.yaml` | `./phase3/verify-phase3.sh` | **21/21** |
| **Phase 4** | Production hardening & repo completion: strict duplicate-key YAML loader, NFKC/case-folded path guard, AST `test_acNN` checker, fail-closed review grader, dual-sided staging/prod NetworkPolicy (`network_dual.rego`), calendar-aware median/MAD maintain bands, live `AF_UNIX` DLP + atomic budget gateway, `verify-all.sh`, SHA-pinned CI | `./phase4/verify-phase4.sh` | **18/18** |

---

## Quickstart

Requires Linux, Python 3.12+ (`.venv`), Copier 9.x, and OPA 1.23.3 at `./tools/bin/opa`.

```bash
# Run every phase (Phases 0–4), strict OPA check across all 15 Rego v1 modules, and pytest (0 skipped):
./verify-all.sh

# Or run any individual phase:
./verify.sh
./phase1/verify-phase1.sh
./phase2/verify-phase2.sh
./phase3/verify-phase3.sh
./phase4/verify-phase4.sh
```

Reports are emitted under `reports/verify-*-report.json` and `reports/verify-all-report.json`.

---

## Real vs. Simulated Matrix

| Capability | Status | Implementation |
|---|---|---|
| OPA Rego v1 policy enforcement (15 modules) | **Real** | `./tools/bin/opa` v1.23.3 (`opa check --strict`) |
| Copier blueprint stamping, update, & rollback | **Real** | Copier 9.19.2 (`copier copy`, `update`, `recopy`) |
| Data/stream/feature/ML pipelines & evals | **Real** | DuckDB 2.0.1 + Python deterministic fixtures & defect injection |
| CycloneDX SBOM, SLSA provenance, SHA-256 tamper packs | **Real** | Deterministic SHA-256 digests verified by `compliance.rego` |
| Live `AF_UNIX` DLP + atomic budget model gateway | **Real** | `phase4/gateway/gateway_server.py` (local upstream handler) |
| Hardened YAML/path/AST/review/calendar primitives | **Real** | `phase4/hardening/`, `phase4/maintain/` |
| Kubernetes cluster, Kafka/Flink, online feature store, MLflow, Backstage server | **Simulated** | Static K8s NetworkPolicy + OPA dual-sided checks, JSONL/DuckDB stand-ins, MLflow-compatible JSON, Backstage JSON Schema |
| GitHub Apps/OIDC identities & cosign signing | **Simulated** | Local git commits/actor checks & `unsigned-local` signing |
