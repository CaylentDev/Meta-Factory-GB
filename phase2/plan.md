# Plan: Phase 2 Reference Evals and Canary Fleet

Implements `phase2/spec.md` after Michael's G0 approval. Status: proposed. No Phase 2 implementation code written.

## 1. Current local state (checked December 25, 2026)

- Repo `/workspace/meta-factory/phase0-golden-factory`, `main` at `c9d095d`; working tree clean; no `phase2/` before this checkpoint.
- Present: `.venv` with Copier 9.19.2, pytest, PyYAML, jsonschema, DuckDB; static `tools/bin/opa` 1.23.3; git.
- **New `.venv` packages needed: none.**
- Reused from Phase 1: `l2/generator/stamp.py` (`stamp_factory`, `validate_manifest_l2`), `l2/generator/upgrade.py` (`run_copier_update`), manifests, supply-chain SBOM/provenance, policy bundle.

## 2. Real vs. simulated boundaries

| Component | Phase 2 status |
|---|---|
| Copier render, `copier update` dry-run/apply, rollback | real |
| OPA/Rego evaluation | real |
| JSON Schema validation | real |
| DuckDB / RAG smoke and benchmark builds | real |
| Phase 0 and Phase 1 regression suites | real |
| Agent nondeterminism for pass@3 | simulated: scripted per-run outcomes |
| Model spend and CI minutes | simulated: metered counters in eval reports |
| Upgrade PRs on GitHub | simulated: local git upgrade commits |
| Soak period | simulated: configurable consecutive green runs |
| Signed release | simulated: `unsigned-local` |
| Scheduled drift job | simulated: on-demand scanner invocation |
| Nightly schedule | simulated: on-demand Full-tier invocation |

## 3. Proposed file tree (additions only)

```
phase0-golden-factory/
  reference-factories/
    profiles.yaml                      # registry: enabled batch-elt, rag-agent; reserved Phase 3 profiles
    benchmarks/{batch-elt,rag-agent}/{manifest.yaml,spec.md}
    affected-profile-map.yaml          # path -> profiles; shared/model/prompt/harness -> all
  l2/evals/
    fast_tier.py  full_tier.py  affected_profiles.py  budget.py  release_gate.py
    fixtures/run-outcomes/*.json       # scripted pass/fail per run for pass@3
  l2/rollout/
    fleet-registry.yaml  rings.yaml  controller.py  rollback.py
  l2/drift/
    scanner.py
  l2/feedback/
    intake.py  state/                  # weekly counters, queued intents
  policy-sim/
    rego/{release,rollout,feedback}.rego
    config/{eval-budget.yaml,feedback-limits.yaml}   # policy-owned
  phase2/
    intent.md  spec.md  plan.md
    baseline-phase0-phase1-hashes.json
    contracts/failure_signature.contract.yaml
    evals/{fast,full,rollout,drift,feedback,regression}/
    tests/run_phase2_suite.py
    verify-phase2.sh
    VERIFICATION.md
    reports/
```

## 4. Implementation order

1. Record baseline SHA-256 hashes of all Phase 0/1 tracked files (excluding regenerated `reports/`); run both prior suites.
2. Reference factories, benchmark specs, profile registry, affected-profile map.
3. Fast tier and affected-profile detector.
4. Full tier, pass@3 comparison, budget cap, release-candidate gate.
5. Fleet registry, rollout controller, promotion gates, rollback.
6. Drift scanner.
7. Feedback intake with signature contract, threshold, rate limit, triage flag.
8. New Rego modules; add them to the policy bundle only if that does not modify the existing `bundle.yaml` (otherwise a new `bundle-phase2.yaml`).
9. Phase 2 tests, `verify-phase2.sh`, `VERIFICATION.md`; rerun Phase 0 and Phase 1 suites; confirm baseline hashes unchanged.

## 5. Positive and negative test matrix

| ID | Type | Scenario | Expected |
|---|---|---|---|
| P2-1 | Positive | Valid candidate blueprint passes Fast tier (render, dry-run, OPA, negatives, smoke, affected benchmarks) | Pass |
| P2-2 | Positive | Detector: shared core / model / prompt / agent / harness change -> all enabled profiles, 3 runs for model/prompt/agent/harness; `rag-agent` overlay change -> `rag-agent` only, 1 run; unmapped path -> all | Correct sets and run counts |
| P2-3 | Positive | Full tier on good candidate: all enabled profiles x 3 runs, 100% deterministic/negative, non-regressing pass@3, within budget | Pass; release candidate eligible |
| P2-4 | Positive | Good release rolls Ring 0 -> Ring 1 -> Ring 2 -> Ring 3 via `copier update`, with soak and Ring 3 policy-owner sign-off | All rings on candidate version |
| P2-5 | Positive | Rollback of Ring 3 (and fleet) to previous pinned version | Lock files match previous version/digest |
| P2-6 | Positive | Drift scan of clean fleet | No drift |
| P2-7 | Positive | Same deterministic signature from 2 distinct factories | Draft L2 `intent.md` opened with `triage_required: true` |
| P2-8 | Positive | Phase 0 `./verify.sh` and Phase 1 `./phase1/verify-phase1.sh`; baseline hashes | 19/19 and 21/21; unchanged |
| N2-1 | Negative | Deliberately broken blueprint change (for example smoke-breaking template edit) | Fast tier blocks |
| N2-2 | Negative | Candidate with lower pass@3 than previous version on one profile | Full tier blocks |
| N2-3 | Negative | Full tier projected cost exceeds budget cap | `blocked_budget`; no profiles skipped; policy-owner decision required |
| N2-4 | Negative | Release candidate without passing Full tier on same digest, or Fast tier failed | Not eligible |
| N2-5 | Negative | Promote Ring 0 -> Ring 2 skipping Ring 1; promote to Ring 3 without policy-owner sign-off | Blocked by OPA |
| N2-6 | Negative | Promote while previous ring not green or soak unsatisfied | Blocked |
| N2-7 | Negative | Unauthorized edit to protected path (`REVIEW.md`, `.copier-answers.yml`, `.claude/agents/`) in a fleet factory | `unauthorized_drift`; releases blocked |
| N2-8 | Negative | Stale blueprint pin; missing `.factory-lock.yaml`; lock/answers mismatch | Reported |
| N2-9 | Negative | Raw incident prose / free-text payload, or signature missing tuple fields; same signature from one factory twice | Rejected; no intent opened |
| N2-10 | Negative | Fourth auto-opened intent in the same ISO week | Queued, not opened |
| N2-11 | Negative | OPA, Copier, or policy config missing | Fail closed |

Totals: 8 positive, 11 negative.

## 6. Report schema

`reports/verify-phase2-report.json`, schema `metafactory/phase2-verify-report/v1`: same shape as Phase 1 plus `prior_regressions` (`phase0`, `phase1` passed/failed/total) and `prior_files_unchanged`. Validated with jsonschema.

## 7. Risks and mitigations

- **Scripted pass@3** proves gating logic, not model variance; recorded in `VERIFICATION.md`.
- **Affected-profile misses (Section 8.2 #3):** unmapped paths fail safe to all profiles; Full tier still covers all profiles nightly.
- **Signature specificity (Section 8.2 #4):** record grouping behavior on sample signatures.
- **Scope creep into Phase 3:** profile registry hooks only.

## 8. Stop point

Build starts only after Michael approves `phase2/intent.md`, `phase2/spec.md`, and this `plan.md`.
