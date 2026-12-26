# Phase 3 Verification Guide (Cross-Harness Audit)

Governing spec: `phase3/spec.md` | Plan: `phase3/plan.md` | Blueprint: `Meta-Factory-Reference-Architecture-v1.0.md` (Section 7 Phase 3, Sections 2, 4, 5).

## 1. Quick run

```bash
./phase3/verify-phase3.sh
```

Exits `0` only when:
1. All **14** Rego v1 modules pass `./tools/bin/opa check --strict policy-sim/rego/` with zero warnings.
2. All **21** Phase 3 tests (**10 positive**, **11 negative**) pass.
3. All prior suites pass: Phase 0 (**19/19**), Phase 1 (**21/21**), Phase 2 (**19/19**) = **80/80 total**.
4. All **192** tracked Phase 0–2 baseline files remain byte-identical to `phase3/baseline-phase0-2-hashes.json`.
5. `reports/verify-phase3-report.json` validates against `policy-sim/schemas/verify-phase3-report-v1.schema.json` (`metafactory/phase3-verify-report/v1`).

## 2. Requirements-to-tests matrix

| Req | Deliverable / Policy | Tests | Status |
|---|---|---|---|
| FR-1 | `l2/blueprint-phase3/` (v1.5.0), `reference-factories/profiles-phase3.yaml`, `policy-sim/rego/manifest_phase3.rego`, `l2/generator/stamp_phase3.py` | P3-9, P3-10, N3-1, N3-2, N3-3 | real (Copier + OPA) |
| FR-2 | `streaming` overlay (schema evolution, DLQ, watermark/late events, latency SLO, PII) | P3-1, N3-4 | real pipeline/evals on synthetic JSONL + DuckDB (broker simulated) |
| FR-3 | `feature-pipeline` overlay (point-in-time AS-OF join, skew, null-rate, freshness) | P3-2, N3-4 | real SQL/evals on DuckDB (online store simulated) |
| FR-4 | `ml-training` overlay (reproducible GD, leakage guard, metric/regression evals, MLflow JSON) | P3-3, N3-4 | real training/evals (MLflow server simulated) |
| FR-5 | `l2/evals/full_tier_phase3.py` (5 profiles x 3 runs = 15 runs, pass@3, budget cap) | P3-4, N3-5 | real Copier/OPA + scripted pass@3 outcomes |
| FR-6 | `l2/metrics/aggregator.py`, `phase3/contracts/fleet_metrics.contract.yaml` (7 Section 7 measures) | P3-5 | real deterministic aggregation on fixture artifacts |
| FR-7 | `policy-sim/rego/cost.rego`, `policy-sim/config/cost-budgets.yaml`, `l2/cost/controller.py` | P3-6, N3-6 | real OPA policy (metered cost inputs simulated) |
| FR-8 | `l2/compliance/{evidence_pack,verify_pack}.py`, `policy-sim/rego/compliance.rego` | P3-7, N3-7, N3-8 | real SHA-256 tamper checks + OPA (`unsigned-local`) |
| FR-9 | `catalog-info.yaml.jinja`, `phase3/schemas/backstage-catalog-v1.schema.json` | P3-8, N3-9 | real JSON Schema validation (Backstage portal simulated) |
| FR-10 | `phase3/verify-phase3.sh`, `phase3/tests/run_phase3_suite.py`, `phase3/VERIFICATION.md` | P3-10, N3-10, N3-11 | real cross-harness runner + fail-closed checks |

## 3. Compatibility guarantee

- `l2/blueprint/`, `reference-factories/profiles.yaml`, and `policy-sim/rego/manifest_phase1.rego` are untouched.
- Phase 1 test `N1-2` (and Phase 3 test `N3-2`) confirm `manifest_phase1.rego` still rejects `streaming`.
- `P3-10` recomputes SHA-256 for all 192 tracked Phase 0–2 source files and asserts zero drift.

## 4. Real vs. simulated boundaries

- **Real:** Copier `copy`, OPA 1.23.3 Rego v1 evaluation (all 14 modules), JSON Schema validation, DuckDB/Python domain pipelines and evals, SHA-256 evidence pack tamper verification, and Phase 0/1/2/3 regression suites.
- **Simulated:** Kafka/Flink broker (JSONL + DuckDB), online feature store (DuckDB table), MLflow server (MLflow-compatible JSON), Backstage IDP portal (descriptor + schema only), fleet cost usage (metered fixture records), and artifact signing (`unsigned-local`).
