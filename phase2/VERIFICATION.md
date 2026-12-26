# Phase 2 Cross-Harness Verification Map (`phase2/VERIFICATION.md`)

| | |
|---|---|
| Governing Blueprint | `/workspace/meta-factory/Meta-Factory-Reference-Architecture-v1.0.md` (Sections 2.3, 5.1, 5.4, 5.5, 7, 8.2) |
| Harness | `grok-bot-research` |
| Verification Entrypoint | `./phase2/verify-phase2.sh` (emits `reports/verify-phase2-report.json`, schema `metafactory/phase2-verify-report/v1`) |
| Policy Engine | Real static Linux amd64 `./tools/bin/opa` (OPA v1.23.3, all 11 Rego v1 modules pass `opa check --strict`) |
| Scaffolder | Real Copier (`.venv/bin/copier`, v9.19.2) for render, `copier update` dry-run/apply, and rollback |
| Prior Baselines | Phase 0 (`19/19`) and Phase 1 (`21/21`) frozen at `c9d095d` and verified byte-identical |

## 1. Real vs. Simulated Boundary

| Component | Status | Implementation in Phase 2 |
|---|---|---|
| Copier render, `copier update` dry-run/apply, rollback | **real** | `.venv/bin/copier` v9.19.2 against git-tagged blueprint `v1.3.0`, `v1.4.0`, `v1.4.0-broken` |
| OPA / Rego v1 evaluation (11 modules) | **real** | `./tools/bin/opa` v1.23.3 evaluating `release.rego`, `rollout.rego`, `feedback.rego` + 8 prior modules |
| JSON Schema validation | **real** | `jsonschema` validating `verify-phase2-report-v1` |
| DuckDB & RAG smoke tests | **real** | Executed inside Fast tier, Full tier, and every canary ring upgrade |
| Phase 0 & Phase 1 regression + file-hash check | **real** | Executes `./verify.sh` (19/19), `./phase1/verify-phase1.sh` (21/21), and checks `phase2/baseline-phase0-phase1-hashes.json` |
| Agent nondeterminism for `pass@3` | **simulated** | Scripted per-run boolean outcomes combined with real deterministic smoke checks |
| Model spend & CI minutes | **simulated** | Metered counters checked against policy-owned `policy-sim/config/eval-budget.yaml` |
| GitHub Upgrade PRs | **simulated** | Local git upgrade/revert commits per fleet factory |
| Soak period | **simulated** | Configurable consecutive green runs per ring (default `1`) |
| Signed release candidate | **simulated** | Marked `unsigned-local` (no `cosign`) |
| Scheduled drift / nightly Full-tier cron | **simulated** | On-demand runner invocation |

## 2. Architectural Invariant Traceability Matrix

| Invariant (v1.0 Ref) | Implementation Files | OPA Rules / Configs | Proven By |
|---|---|---|---|
| **Fast-tier PR-blocking evals** (5.4, 7) | `l2/evals/fast_tier.py`, `reference-factories/profiles.yaml` | Real `copier copy`, `copier update --pretend`, negative manifest check, smoke | **P2-1**, **N2-1** |
| **Deterministic affected-profile detector** (5.4, 8.2 #3) | `l2/evals/affected_profiles.py`, `reference-factories/affected-profile-map.yaml` | Shared/unmapped -> all; model/prompt/agent/harness -> all x 3; overlay -> 1 profile | **P2-2** |
| **Full-tier pass@3 non-regression & budget cap** (5.4, 7) | `l2/evals/full_tier.py`, `policy-sim/config/eval-budget.yaml` | `FULL-PASS3-REGRESSION`, `FULL-BUDGET-001`, `profiles_skipped == 0` | **P2-3**, **N2-2**, **N2-3** |
| **Release-candidate eligibility gate** (5.4, 5.5) | `l2/evals/release_gate.py`, `policy-sim/rego/release.rego` | `REL-001..008` | **P2-3**, **N2-3**, **N2-4** |
| **4-Ring canary rollout, soak, Ring 3 sign-off & rollback** (5.1, 5.5) | `l2/rollout/controller.py`, `l2/rollout/rings.yaml`, `policy-sim/rego/rollout.rego` | `ROLL-001..006`, real `copier update` rollback | **P2-4**, **P2-5**, **N2-5**, **N2-6** |
| **Fleet drift detection (tamper, stale pin, missing/mismatched lock)** (5.1) | `l2/drift/scanner.py` | Re-render pinned ref via Copier + protected-path SHA-256 comparison | **P2-6**, **N2-7**, **N2-8** |
| **Hardened L1->L2 upward feedback (Contract C)** (2.3) | `l2/feedback/intake.py`, `phase2/contracts/failure_signature.contract.yaml`, `policy-sim/config/feedback-limits.yaml`, `policy-sim/rego/feedback.rego` | `FB-001..004`, `FB-OPEN-001..003` (>=2 factories, 3/ISO week, `triage_required: true`) | **P2-7**, **N2-9**, **N2-10** |
| **Fail-closed on missing OPA, Copier, or policy config** (5.2) | `policy-sim/lib/opa_client.py`, `l2/generator/stamp.py`, `l2/evals/full_tier.py` | `OpaUnavailableError`, `CopierUnavailableError`, `FileNotFoundError` | **N2-11** |
| **Phase 0 & Phase 1 immutability and regression** (7) | `phase2/baseline-phase0-phase1-hashes.json`, `./verify.sh`, `./phase1/verify-phase1.sh` | 19/19 + 21/21 + SHA-256 baseline match | **P2-8** |
