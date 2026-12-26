# Plan: Phase 3 Multi-Domain Scaling

Implements `phase3/spec.md` after Michael's G0 approval. Status: proposed. No Phase 3 implementation code written.

## 1. Current local state (checked December 25, 2026)

- Repo `main` at `ef6dbec`; working tree clean; no `phase3/` before this checkpoint.
- Present: Copier 9.19.2, OPA 1.23.3, pytest, PyYAML, jsonschema, DuckDB. **New `.venv` packages needed: none.**
- Compatibility facts: `policy-sim/rego/manifest_phase1.rego` hard-codes `supported_profiles := {"batch-elt", "rag-agent"}`, and Phase 1 `N1-2` asserts `streaming` is rejected. `l2/evals/fast_tier.py`, `full_tier.py`, and `affected_profiles.py` read `reference-factories/profiles.yaml`, where only two profiles are enabled.

## 2. Compatibility strategy

- Add `l2/blueprint-phase3/` (copy of `l2/blueprint/` + new overlays), `reference-factories/profiles-phase3.yaml`, `policy-sim/rego/manifest_phase3.rego`, `l2/generator/stamp_phase3.py`, `l2/evals/full_tier_phase3.py`.
- Do not edit `l2/blueprint/`, `reference-factories/profiles.yaml`, `manifest_phase1.rego`, or any Phase 0-2 file.
- Record SHA-256 baseline of all Phase 0-2 tracked files (excluding regenerated reports/evidence) and check it in the regression test.

## 3. Real vs. simulated boundaries

| Component | Phase 3 status |
|---|---|
| Copier `copy` from Phase 3 blueprint | real |
| OPA/Rego evaluation | real |
| JSON Schema validation (manifests, Backstage descriptor, report) | real |
| DuckDB/Python pipeline execution for new profiles | real |
| SHA-256 evidence manifest and tamper check | real |
| Phase 0/1/2 regression suites | real |
| Kafka/Flink broker, online feature store, MLflow server | simulated: synthetic files, DuckDB tables, MLflow-compatible JSON |
| Backstage portal | simulated: descriptor file + schema only |
| Cost usage | simulated: metered fixture records |
| Signing | simulated: `unsigned-local` |

## 4. Proposed file tree (additions only)

```
phase0-golden-factory/
  l2/blueprint-phase3/                 # copy of l2/blueprint + streaming, feature-pipeline, ml-training overlays + catalog-info.yaml.jinja
  l2/generator/stamp_phase3.py
  l2/evals/full_tier_phase3.py
  l2/manifests/{events.streaming,customer-features.feature-pipeline,risk-model.ml-training}.yaml
  l2/metrics/{aggregator.py,fixtures/}
  l2/cost/controller.py
  l2/compliance/{evidence_pack.py,verify_pack.py}
  reference-factories/profiles-phase3.yaml
  policy-sim/rego/{manifest_phase3,cost,compliance}.rego
  policy-sim/config/cost-budgets.yaml
  phase3/
    intent.md  spec.md  plan.md
    baseline-phase0-2-hashes.json
    contracts/fleet_metrics.contract.yaml
    schemas/backstage-catalog-v1.schema.json
    tests/run_phase3_suite.py
    verify-phase3.sh
    VERIFICATION.md
    reports/
```

## 5. Implementation order

1. Record baseline hashes; run Phase 0, 1, 2 suites.
2. Copy blueprint to `l2/blueprint-phase3/`; add three overlays, profile registry, `manifest_phase3.rego`, manifests, `stamp_phase3.py`.
3. Profile pipelines, synthetic fixture generators, and evals for each new profile.
4. 5 x 3 Full-tier runner.
5. Fleet metrics aggregator and contract.
6. Cost controls and `cost.rego`.
7. Evidence pack generator, verifier, `compliance.rego`.
8. Backstage descriptor and schema.
9. Tests, `verify-phase3.sh`, `VERIFICATION.md`; rerun prior suites; confirm baseline unchanged.

## 6. Positive and negative test matrix

| ID | Type | Scenario | Expected |
|---|---|---|---|
| P3-1 | Positive | `copier copy` `streaming` factory | Smoke passes; schema-evolution, DLQ, late-event, latency, PII evals pass; SBOM present |
| P3-2 | Positive | `copier copy` `feature-pipeline` factory | Point-in-time join, skew, null-rate, freshness evals pass; SBOM present |
| P3-3 | Positive | `copier copy` `ml-training` factory | Leakage guard, metric threshold, regression eval pass; MLflow-compatible metadata present; SBOM present |
| P3-4 | Positive | Full-tier 5 profiles x 3 runs on good candidate | 15 runs; pass; non-regressing pass@3 |
| P3-5 | Positive | Fleet metrics from fixture artifacts | All seven measures match expected values; missing input -> `insufficient_data` |
| P3-6 | Positive | Within-budget factory and fleet usage | Allowed |
| P3-7 | Positive | Evidence pack for each profile | Complete per `compliance.rego`; hashes verify |
| P3-8 | Positive | Stamped `catalog-info.yaml` | Schema-valid |
| P3-9 | Positive | Phase 3 manifest validation accepts all five profiles | Accepted |
| P3-10 | Positive | Phase 0, 1, 2 suites and baseline hashes | 19/19, 21/21, 19/19; unchanged |
| N3-1 | Negative | Unknown profile in Phase 3 validation | Rejected |
| N3-2 | Negative | `streaming` validated by Phase 1 policy (`manifest_phase1.rego`) | Still rejected (compatibility) |
| N3-3 | Negative | Module outside a new profile's menu; `regulated` + `masked` on new profile | Rejected |
| N3-4 | Negative | Seeded defects: breaking schema not dead-lettered; future-leaking point-in-time join; train/val leakage | Profile evals fail |
| N3-5 | Negative | pass@3 regression on one of the five profiles; budget cap exceeded | Full tier blocks; no profiles skipped |
| N3-6 | Negative | Over-budget factory or fleet usage | Blocked or flagged; gates unchanged |
| N3-7 | Negative | Evidence pack missing a required artifact | Rejected by `compliance.rego` |
| N3-8 | Negative | Evidence pack file modified, or unlisted file added | Tamper detected |
| N3-9 | Negative | Invalid Backstage descriptor | Rejected by schema |
| N3-10 | Negative | Protected-path edit in a new-profile factory | Blocked |
| N3-11 | Negative | OPA, Copier, or policy config missing | Fail closed |

Totals: 10 positive, 11 negative.

## 7. Report schema

`reports/verify-phase3-report.json`, schema `metafactory/phase3-verify-report/v1`: Phase 2 shape with `prior_regressions` covering `phase0`, `phase1`, `phase2`, and `prior_files_unchanged`.

## 8. Risks and mitigations

- **Blueprint duplication drift:** Phase 3 blueprint is a copy; record its source digest and test that shared core files match `l2/blueprint/` except documented additions.
- **Simulated streaming/feature/ML runtimes:** prove logic on synthetic fixtures; note limits in `VERIFICATION.md`.
- **Governance burden:** evidence packs and metrics make fleet state auditable.

## 9. Stop point

Build starts only after Michael approves `phase3/intent.md`, `phase3/spec.md`, and this `plan.md`.
