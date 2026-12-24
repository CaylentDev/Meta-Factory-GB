# Phase 0 Cross-Harness Verification Map (`VERIFICATION.md`)

| | |
|---|---|
| Governing Blueprint | `/workspace/meta-factory/Meta-Factory-Reference-Architecture-v1.0.md` |
| Harness | `grok-bot-research` |
| Verification Entrypoint | `./verify.sh` (emits `reports/verify-report.json`, schema `metafactory/phase0-verify-report/v1`) |
| Policy Engine | Real static Linux amd64 `./tools/bin/opa` (OPA v1.23.3, Rego v1, `opa check --strict`) |
| Local Decisions Locked | D1 (human gate after staging), D2 (deploy verified PR branch by commit SHA), D3 (combined approvals allowed for `standard`), D4 (independent Plan Reviewer agent for `standard`) |

## 1. Real vs. Simulated Boundary

| Component | Status | Implementation in Phase 0 |
|---|---|---|
| OPA / Rego policy evaluation | **real** | `./tools/bin/opa` (v1.23.3) invoked via `policy-sim/lib/opa_client.py` against `policy-sim/rego/*.rego` (fail-closed) |
| JSON Schema validation | **real** | `jsonschema` validating `factory-manifest-v1`, `spec-contract-v1`, and `verify-report-v1` |
| DuckDB SQL execution & snapshots | **real** (stand-in for Iceberg) | DuckDB v2.0.1 running `pipelines/models/*.sql` + snapshot registry in `production/snapshots.json` |
| Git commit chain, PR branch, `main` isolation | **real** | Isolated local git repo + bare remote; `main` stays untouched until human merge gate |
| Two-pass TDD lock & SHA-256 verification | **real** | `policy-sim/hooks/lock_guard.py` + `platform/locks/lock.json` |
| OpenLineage emission | **simulated** (real JSON format) | `pipelines/run.py` emits OpenLineage v2-0-2 `START`/`COMPLETE` JSON events to `staging/<sha>/lineage/` |
| dbt / Dagster runtime | **simulated** | `pipelines/run.py` + `orchestration/assets.yaml` execute SQL models in dependency order |
| OCI image + Sigstore cosign | **simulated** | Content-addressed tarball + SHA-256 digest + CycloneDX 1.6 JSON SBOM (`signature: "unsigned-local"`) |
| GitHub Apps & Org Rulesets | **simulated** | Named actor strings (`factory-test-author[bot]`, `factory-builder[bot]`, `factory-deployer[bot]`, `factory-reviewer[bot]`) + SHA-bound `approvals.json` |
| Kubernetes staging + NetworkPolicy | **simulated** | Local `staging/<sha>/` directory; static check ensures zero production credentials/endpoints |
| Live LLM agent sessions | **simulated** | Deterministic replayable outputs under `tests/agent_outputs/`; all gates judge deterministically |

## 2. Architectural Invariant Traceability Matrix

| Invariant (v1.0 Ref) | Implementation Files | OPA Rules / Hooks | Proven By |
|---|---|---|---|
| **G0 Spec approval completeness** (3.3, 4.2, 4.5) | `policy-sim/gates/g0_spec_approval.py`, `policy-sim/lib/frontmatter.py` | `approvals.rego` (`G0-001`, `G0-002`, `G0-003`) | **P1**, **P2**, **N1** |
| **Classification ceiling (inputs & outputs)** (4.1, 4.2) | `policy-sim/gates/g0_spec_approval.py` | `spec.rego` (`SPEC-001`, `SPEC-002`) | **P1**, **N6** |
| **Regulated staging data rule** (4.1, 5.2) | `policy-sim/gates/g0_spec_approval.py` | `manifest.rego` (`MANIFEST-001`) | **N12** |
| **Two-pass TDD lock (`contracts/`, `evals/`)** (3.3, 4.4, 5.2) | `policy-sim/hooks/lock_guard.py`, `policy-sim/gates/g3_locked_suites.py` | `paths.rego` (`PATH-003`), `check_write_hook`, `verify_lock` | **P3**, **N2**, **N3** |
| **Plan scope & eval traceability (G1a)** (3.3, 4.4) | `policy-sim/gates/g1a_plan_scope.py` | `paths.rego`, `spec-contract-v1.schema.json` | **P1**, **P2** |
| **Independent Plan Reviewer + hazard linter (G1b)** (3.3, 8.2 #2) | `policy-sim/gates/g1b_plan_review.py`, `tests/agent_outputs/plan-reviewer/g1b_pass.json` | Separate `factory-reviewer[bot]` session + deterministic hazard lint | **P1**, **P2** |
| **Build, unit tests, secret scan (G2)** (3.3, 4.4) | `policy-sim/gates/g2_build.py`, `factory-claims-analytics/pipelines/tests/test_redact.py` | `py_compile`, `pytest`, regex secret scan | **P1**, **P2** |
| **Locked DQ, contract & PII evals (G3)** (3.3, 4.4, 4.5) | `policy-sim/gates/g3_locked_suites.py`, `factory-claims-analytics/evals/**` | `verify_lock` + 5 locked evals + contract check | **P1**, **P2**, **P3** |
| **Protected paths & L2-owned `infra/`** (4.3, 5.2) | `policy-sim/hooks/protected_path_guard.py` | `paths.rego` (`PATH-001`, `PATH-002`) | **N4**, **N5** |
| **Additive-only `REVIEW.local.md`** (4.3, 5.2) | `policy-sim/hooks/protected_path_guard.py` | `paths.rego` (`PATH-004`) | **N5** |
| **Rubric-constrained Review (G4) — no downgrading** (3.3, 4.4) | `policy-sim/gates/g4_review.py`, `policy-sim/review/rubric.yaml` | `G4-MALFORMED-DOWNGRADE`, `G4-BLOCKER` | **P1**, **P6**, **N7** |
| **Autonomous staging deploy decoupled from `main`** (3.3, 4.4, D2) | `policy-sim/gates/staging_deploy.py` | `DEPLOY-001` (`factory-deployer[bot]`), `DEPLOY-002` (G0–G4 green) | **P1**, **N11** |
| **Staging acceptance & release record (G5)** (3.3, 4.4, 4.5) | `policy-sim/gates/g5_staging_acceptance.py` | `contract_valid`, `all_evals_pass`, `lineage_emitted` | **P1** |
| **Single human gate: merge to `main` + prod shadow/rollback** (3.3, 4.5, D1/D3) | `policy-sim/gates/human_gate_merge.py`, `policy-sim/gates/human_gate_prod.py` | `approvals.rego` (`MERGE-001..003`, `PROD-001..003`) | **P4**, **N8**, **N9**, **N10** |
| **Seasonality-aware Maintain loop & Contract C signature** (2.3, 4.5) | `policy-sim/gates/maintain_bands.py`, `factory-claims-analytics/bands.yaml` | Day-of-week + holiday baseline detector | **P5** |
| **Fail-closed policy engine** (5.2) | `policy-sim/lib/opa_client.py` | `OpaUnavailableError` on missing/broken OPA binary | **N13** |

## 3. Deliberate Deviations & Open Assumptions

1. **No L2 Copier generation in Phase 0:** `.factory-lock.yaml` and `.copier-answers.yml` are hand-populated placeholders ready for Phase 1.
2. **Unsigned local bundles:** `cosign` is not installed on this box; SBOM records `signature: "unsigned-local"`.
3. **Simulated GitHub App identities:** Phase 0 validation note 5 (installing and auditing real org-level GitHub Apps with OIDC tokens) remains for the first live GitHub org rollout.
4. **Replayed agent sessions:** Proves deterministic gate enforcement and end-to-end orchestration; live model quality evaluation (notes 1–2) can be layered on without changing any gate code.
