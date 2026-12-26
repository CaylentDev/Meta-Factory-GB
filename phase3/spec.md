---
spec_contract:
  schema: metafactory/spec-contract/v1
  risk_tier: standard
  allowed_paths:
    - l2/blueprint-phase3/
    - l2/generator/stamp_phase3.py
    - l2/evals/full_tier_phase3.py
    - l2/metrics/
    - l2/cost/
    - l2/compliance/
    - l2/manifests/
    - reference-factories/profiles-phase3.yaml
    - policy-sim/
    - phase3/
  locked_paths: [phase3/evals/, phase3/contracts/]
  datasets:
    inputs:
      - { name: factory_manifest, classification: internal }
      - { name: fleet_artifacts, classification: internal }
      - { name: cost_usage_records, classification: internal }
    outputs:
      - { name: generated_child_factory, format: git-repo, partition_by: [profile], classification: internal }
      - { name: fleet_metrics_report, format: json, partition_by: [period], classification: internal }
      - { name: compliance_evidence_pack, format: directory, partition_by: [factory], classification: internal }
  contracts:
    - phase3/contracts/fleet_metrics.contract.yaml
  evals:
    - { id: new_profiles_stamp_and_smoke, path: phase3/evals/profiles/, threshold: "failures == 0" }
    - { id: streaming_profile_evals, path: phase3/evals/profiles/, threshold: "all pass" }
    - { id: feature_pipeline_profile_evals, path: phase3/evals/profiles/, threshold: "all pass" }
    - { id: ml_training_profile_evals, path: phase3/evals/profiles/, threshold: "all pass" }
    - { id: full_tier_5x3_matrix, path: phase3/evals/full/, threshold: "15 runs recorded" }
    - { id: fleet_metrics_seven_measures, path: phase3/evals/metrics/, threshold: "mismatches == 0" }
    - { id: cost_controls_enforced, path: phase3/evals/cost/, threshold: "escapes == 0" }
    - { id: evidence_pack_complete_and_tamper_evident, path: phase3/evals/compliance/, threshold: "undetected == 0" }
    - { id: backstage_descriptor_valid, path: phase3/evals/catalog/, threshold: "invalid_accepted == 0" }
    - { id: prior_phases_regression, path: phase3/evals/regression/, threshold: "19/19, 21/21, 19/19 and unchanged" }
  slos:
    freshness: "n/a (build-time)"
    staging_acceptance: [contract_valid, all_evals_pass, lineage_emitted]
  flagged_concerns:
    - { id: FC-P3-1, owner: security-policy-owner, resolution: "Phase 3 profile enablement is additive (versioned blueprint + new Rego module); Phase 1 policy still rejects streaming for the Phase 1 blueprint" }
    - { id: FC-P3-2, owner: security-policy-owner, resolution: "cost controls may block or flag runs but never disable security or eval gates" }
phase3:
  baseline_commit: "ef6dbec"
  profiles_live: [batch-elt, rag-agent, streaming, feature-pipeline, ml-training]
  new_profiles: [streaming, feature-pipeline, ml-training]
  blueprint: { phase1_2: "l2/blueprint", phase3: "l2/blueprint-phase3", version: "1.5.0" }
---
# Spec: Phase 3 Multi-Domain Scaling

Derived from `phase3/intent.md` and `Meta-Factory-Reference-Architecture-v1.0.md` Section 7 (Phase 3) plus Sections 2, 4, 5. The frontmatter reuses the Section 4.2 `spec.yaml` contract shape; the `phase3` block adds build context. Status: awaiting Michael's G0 approval. No Phase 3 implementation code exists.

## 1. Sources

| Source | Description | Classification |
|---|---|---|
| `factory-manifest.yaml` | Team/domain requirements for any of the five profiles | internal |
| Fleet artifacts | Release records, gate results, rollout/rollback records, cost records | internal |
| Cost usage records | Per-change model spend and compute usage | internal |

## 2. Outputs

Generated child factories for all five profiles, a 5 x 3 Full-tier report, a fleet metrics report, cost-control decisions, compliance evidence packs, and Backstage descriptors.

## 3. Functional requirements

**FR-1 Compatibility-preserving profile enablement.**
- `l2/blueprint-phase3/` is a copy of `l2/blueprint/` plus overlays for the three new profiles, versioned `1.5.0`. `l2/blueprint/` is not modified.
- `reference-factories/profiles-phase3.yaml` enables all five profiles. `reference-factories/profiles.yaml` stays unchanged.
- `policy-sim/rego/manifest_phase3.rego` allows all five profiles and defines each profile's module menu. `manifest_phase1.rego` stays unchanged, so Phase 1 `N1-2` still rejects `streaming`.
- `l2/generator/stamp_phase3.py` validates with the Phase 0 schema and `manifest.rego`, plus `manifest_phase3.rego`, then runs real `copier copy` from `l2/blueprint-phase3/`.
- Phase 3 factories keep the Section 4.3 layout, protected paths, lock files, and L1 gates.

**FR-2 `streaming` profile.**
- Pipeline consuming synthetic event files (stand-in for a broker), with schema validation and evolution handling (additive fields accepted, breaking changes routed to a dead-letter queue), event-time watermarks with late events sent to the dead-letter queue, and output to a table.
- Evals: schema-evolution handling correct, dead-letter routing correct, late-event handling correct, p95 processing latency within SLO, and PII checks.

**FR-3 `feature-pipeline` profile.**
- Offline feature table and online feature snapshot (DuckDB stand-ins), with point-in-time joins from an entity/label table to feature history.
- Evals: point-in-time join correctness (no future feature values), offline/online skew within tolerance, null-rate within threshold, freshness SLO.

**FR-4 `ml-training` profile.**
- Reproducible training on synthetic data with fixed seed, train/validation split, and model artifact.
- Evals: leakage guard (no entity overlap or target leakage between train and validation), metric threshold met, no regression beyond tolerance versus the previous model, and MLflow-compatible run metadata (params, metrics, artifact digest, lineage).

**FR-5 Full-tier 5 x 3 matrix.**
- `l2/evals/full_tier_phase3.py` iterates the Phase 3 registry's enabled profiles, regenerates each from `l2/blueprint-phase3/`, and runs each profile's benchmark 3 times (15 runs).
- Same rules as Phase 2: deterministic and negative checks 100%, non-regressing pass@3 per profile, policy-owned budget cap blocks without skipping profiles.

**FR-6 Fleet metrics aggregator (Section 7 success measures).**
- Computes from deterministic artifacts: time from approved spec to staging; share of changes reaching staging without human repair; share of staging-proven changes approved at the human gate without rework; gate escape rate (defects found after staging); L2 upgrade lead time; rollback success rate; cost per change.
- Missing inputs are reported as `insufficient_data`, never as zero.

**FR-7 Fleet cost controls.**
- Policy-owned `policy-sim/config/cost-budgets.yaml`: per-factory per-change budget and fleet-wide budget.
- `cost.rego` returns `block` or `flag` decisions for over-budget runs or runaway factories. It never disables or relaxes security, policy, or eval gates.

**FR-8 Compliance evidence packs.**
- Per child factory, a self-contained pack bundling: `factory-manifest.yaml`, `.factory-lock.yaml`, `.copier-answers.yml`, CycloneDX SBOM, SLSA provenance, OPA policy reports, G0-G5 and human merge/prod approval records, drift status, and `evidence-pack-manifest.json` listing each file with its SHA-256.
- `compliance.rego` validates completeness. Verification recomputes hashes to detect tampering, missing files, or unlisted additions.

**FR-9 Optional Backstage descriptor.**
- `catalog-info.yaml` (Backstage `Component` entity, with `System` reference) stamped into Phase 3 child factories and validated against `phase3/schemas/backstage-catalog-v1.schema.json`. The core does not depend on Backstage.

**FR-10 Cross-harness verification.**
- `phase3/verify-phase3.sh` runs all Phase 3 tests plus Phase 0, 1, and 2 suites; writes `reports/verify-phase3-report.json`; exits 0 only if all pass.
- `phase3/VERIFICATION.md` maps requirements to files, rules, and tests, marking `real` vs `simulated`.

## 4. Non-functional and security requirements

- **NFR-1** Phase 0, 1, and 2 files unchanged; suites stay green.
- **NFR-2** Deterministic results; scripted outcomes only as inputs.
- **NFR-3** Fail closed if OPA, Copier, registry, or policy config is missing.
- **NFR-4** Cost controls never weaken security or eval gates.
- **NFR-5** Real Copier and real OPA.
- **NFR-6** Local only; no push.

## 5. Acceptance criteria

| ID | Criterion | Proven by |
|---|---|---|
| AC-1 | Three new profiles stamped and pass smoke, evals, SBOM | P3-1..P3-3 |
| AC-2 | 5 x 3 Full-tier matrix runs and gates correctly | P3-4, N3-5 |
| AC-3 | Seven fleet measures computed correctly | P3-5 |
| AC-4 | Cost controls block/flag over-budget without weakening gates | P3-6, N3-6 |
| AC-5 | Evidence pack complete; tampering detected | P3-7, N3-7, N3-8 |
| AC-6 | Backstage descriptor valid; invalid rejected | P3-8, N3-9 |
| AC-7 | Phase 3 policy accepts all five profiles; Phase 1 policy still rejects `streaming`; unknown profile rejected | P3-9, N3-1, N3-2 |
| AC-8 | Prior phases green and unchanged | P3-10 |

## 6. Scope

In scope: FR-1 to FR-10. Out of scope: real brokers, feature stores, MLflow servers, Backstage, GitHub org, cluster, cloud, signing.

## 7. Flagged concerns

- FC-P3-1 (security-policy-owner): additive profile enablement.
- FC-P3-2 (security-policy-owner): cost controls must not weaken gates.

## 8. Approval

Approver: Michael Parrott (G0 for Phase 3). Approvals are recorded outside this file, bound to the commit SHA of this `spec.md`.
