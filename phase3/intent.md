# Intent: Phase 3 Multi-Domain Scaling

| | |
|---|---|
| Level | L2 Meta-Factory (scaling across teams and domain profiles) |
| Target directory | `/workspace/meta-factory/phase0-golden-factory/phase3/` (artifacts); Phase 3 code proposed under `l2/blueprint-phase3/`, `l2/generator/stamp_phase3.py`, `l2/evals/full_tier_phase3.py`, `l2/metrics/`, `l2/cost/`, `l2/compliance/` and new Rego modules in `policy-sim/rego/` |
| Governing blueprint | `../Meta-Factory-Reference-Architecture-v1.0.md` (Section 7 Phase 3, plus Sections 2, 4, 5) |
| Baseline | Phase 2 pushed to `CaylentDev/Meta-Factory-GB` `main` at `ef6dbec`; Phase 0 19/19, Phase 1 21/21, Phase 2 19/19 (59/59) |
| Methodology | Anthropic AI-native SDLC at L2: Plan (`intent.md`) -> Design (`spec.md` + `spec.yaml`) -> Build (`plan.md`, diff) -> Test -> Deploy -> Maintain. L2 releases keep human platform approval |
| Status | Plan-mode / G0 checkpoint. No Phase 3 code written. Awaiting Michael's approval |
| Date | December 25, 2026 |

## Problem

Phases 0-2 proved the L1 loop, stamped `batch-elt` and `rag-agent` factories from a Copier blueprint, and wrapped L2 changes in tiered evals, canary rings, drift detection, and feedback intake. Only two of the five v1.0 domain profiles are live. Phase 1 policy deliberately rejects `streaming` as not yet available (Phase 1 test `N1-2`). The fleet also lacks the Section 7 success measures, cost controls, compliance evidence packs, and an optional portal descriptor needed to operate several teams.

## Proposed outcome

1. **All five v1.0 profiles live:** add `streaming`, `feature-pipeline`, and `ml-training` through a **versioned Phase 3 blueprint** (`l2/blueprint-phase3/`, copied from `l2/blueprint/` and extended with the three new overlays), a **Phase 3 profile registry** (`reference-factories/profiles-phase3.yaml`), and a **new `manifest_phase3.rego`**. Phase 1's `manifest_phase1.rego` and `reference-factories/profiles.yaml` stay unchanged, so `N1-2` still rejects `streaming` for the Phase 1 blueprint.
   - `streaming`: event/stream processing with schema evolution, dead-letter queue, watermark/late-event handling, and latency SLO evals.
   - `feature-pipeline`: offline/online feature store pipeline with point-in-time join correctness, skew/null-rate, and freshness evals.
   - `ml-training`: reproducible training with a train/validation leakage guard, metric threshold/regression evals, and MLflow-compatible artifact and lineage metadata.
2. **Full 5-profile x 3-run Full-tier matrix** (`l2/evals/full_tier_phase3.py`), keeping Phase 2's rules: 100% deterministic/negative pass, non-regressing pass@3 per profile, and the policy-owned budget cap that never skips profiles.
3. **Fleet metrics aggregator** computing all seven Section 7 success measures from deterministic artifacts.
4. **Fleet cost controls** (`cost.rego`) for per-factory and fleet-wide budgets; over-budget runs are blocked or flagged, never by weakening security or eval gates.
5. **Compliance evidence packs** per child factory with a SHA-256 tamper-evident manifest and OPA completeness validation (`compliance.rego`).
6. **Optional Backstage `catalog-info.yaml`** stamped into Phase 3 child factories and validated against a JSON Schema, without coupling the core to Backstage.
7. **Cross-harness audit:** `phase3/verify-phase3.sh` and `phase3/VERIFICATION.md`, with Phase 0, 1, and 2 suites still green and untouched.

## Affected users and systems

- **Michael Parrott / Breakthru Ventures:** approves this checkpoint at G0 and reviews Phase 3 evidence.
- **Platform team (L2):** owns the Phase 3 blueprint, metrics, and evidence packs.
- **Policy owners:** own cost budgets and compliance completeness rules.
- **Domain teams (simulated):** streaming, feature-store, and ML training teams.
- **Second AI harness:** audits Phase 3 through `phase3/verify-phase3.sh` and `phase3/VERIFICATION.md`.

## Constraints

- **Phase 0, 1, and 2 are frozen:** no edits to existing files, including `l2/blueprint/`, `l2/generator/`, `l2/evals/`, `reference-factories/profiles.yaml`, and existing Rego modules. Phase 3 only adds files.
- **Non-goals:** no real Kafka/Flink, feature store, MLflow server, Backstage instance, GitHub org, cluster, or cloud; no real model calls; no real signing.
- **Local tooling:** Copier 9.19.2, OPA 1.23.3, pytest, PyYAML, jsonschema, DuckDB installed. No new packages expected.
- **Local stand-ins:** streaming, feature, and training pipelines run deterministically on synthetic fixtures (DuckDB / Python), not real brokers or clusters.

## Exit criteria (v1.0 Section 7, Phase 3, plus cross-harness checks)

1. `streaming`, `feature-pipeline`, and `ml-training` factories are stamped with `copier copy` from valid manifests and pass their smoke tests, profile evals, and SBOM generation.
2. The Full-tier matrix runs all 5 profiles x 3 runs and applies pass@3 and budget rules.
3. All seven fleet success measures are computed correctly from fixture artifacts.
4. Cost controls block or flag over-budget runs without weakening gates.
5. Evidence packs are complete, and tampering is detected.
6. Backstage descriptors validate.
7. `phase3/verify-phase3.sh` exits 0 with every test passing; Phase 0 (19/19), Phase 1 (21/21), and Phase 2 (19/19) remain green and untouched.

## Open questions

- Q1: Versioned blueprint directory `l2/blueprint-phase3/` (proposed) vs. additive overlays inside `l2/blueprint/` (rejected, would change Phase 1/2 baseline).
- Q2: Cost budgets: proposed policy-owned placeholders of USD 25 per change per factory (manifest default `budget_usd_per_change`) and a fleet monthly cap.
- Q3: Evidence pack signing stays `unsigned-local` (cosign absent); tamper evidence relies on SHA-256 manifest.
- Q4: Should the Backstage descriptor be stamped by default in Phase 3 factories (proposed, harmless and optional to consume)?
