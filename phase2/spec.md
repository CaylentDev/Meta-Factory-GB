---
spec_contract:
  schema: metafactory/spec-contract/v1
  risk_tier: standard
  allowed_paths:
    - l2/evals/
    - l2/rollout/
    - l2/drift/
    - l2/feedback/
    - reference-factories/
    - policy-sim/
    - phase2/
  locked_paths: [phase2/evals/, phase2/contracts/]
  datasets:
    inputs:
      - { name: blueprint_change, classification: internal }
      - { name: fleet_registry, classification: internal }
      - { name: l1_failure_signatures, classification: internal }
    outputs:
      - { name: eval_tier_report, format: json, partition_by: [tier], classification: internal }
      - { name: rollout_record, format: json, partition_by: [ring], classification: internal }
      - { name: drift_report, format: json, partition_by: [factory], classification: internal }
      - { name: l2_intent_draft, format: markdown, partition_by: [week], classification: internal }
  contracts:
    - phase2/contracts/failure_signature.contract.yaml
  evals:
    - { id: fast_tier_blocks_broken_change, path: phase2/evals/fast/, threshold: "blocked == true" }
    - { id: affected_profile_detection, path: phase2/evals/fast/, threshold: "mismatches == 0" }
    - { id: full_tier_catches_pass3_regression, path: phase2/evals/full/, threshold: "detected == true" }
    - { id: budget_cap_blocks_without_skipping, path: phase2/evals/full/, threshold: "profiles_skipped == 0" }
    - { id: ring_rollout_and_rollback, path: phase2/evals/rollout/, threshold: "failures == 0" }
    - { id: drift_detection, path: phase2/evals/drift/, threshold: "undetected == 0" }
    - { id: feedback_signature_hygiene, path: phase2/evals/feedback/, threshold: "raw_prose_accepted == 0" }
    - { id: phase0_phase1_regression, path: phase2/evals/regression/, threshold: "phase0 == 19/19 and phase1 == 21/21" }
  slos:
    freshness: "Fast tier target 10-15 minutes per L2 PR"
    staging_acceptance: [contract_valid, all_evals_pass, lineage_emitted]
  flagged_concerns:
    - { id: FC-P2-1, owner: security-policy-owner, resolution: "eval budget cap, weekly feedback rate limit, and Ring 3 sign-off live in policy-owned config under policy-sim" }
    - { id: FC-P2-2, owner: security-policy-owner, resolution: "upward feedback accepts only schema-validated deterministic signatures; raw incident prose is rejected" }
phase2:
  baseline_commit: "c9d095d"
  supported_profiles: [batch-elt, rag-agent]
  phase3_profile_hooks: [streaming, feature-pipeline, ml-training]
  blueprint_versions: { previous: "1.3.0", candidate: "1.4.0" }
  rings: [ring-0, ring-1, ring-2, ring-3]
  feedback: { distinct_factory_threshold: 2, weekly_rate_limit: 3 }
---
# Spec: Phase 2 Reference Evals and Canary Fleet

Derived from `phase2/intent.md` and `Meta-Factory-Reference-Architecture-v1.0.md` Sections 2.3, 5.1, 5.4, 5.5, 7, 8.2. The frontmatter reuses the Section 4.2 `spec.yaml` contract shape for the L2 build; the `phase2` block adds build context. Status: awaiting Michael's G0 approval. No Phase 2 implementation code exists.

## 1. Sources

| Source | Description | Classification |
|---|---|---|
| Blueprint change | Diff of `l2/blueprint/` between previous and candidate versions, plus declared changes to model, prompts, agent definitions, or core harness | internal |
| Fleet registry | Git-based list of child factories with ring, profile, and pinned blueprint version/digest | internal |
| L1 failure signatures | Contract C deterministic signatures emitted by child factory CI and monitoring | internal |

## 2. Outputs

Eval tier reports (Fast, Full), release-candidate eligibility decision, rollout and rollback records, drift reports, and draft L2 `intent.md` files awaiting human triage.

## 3. Functional requirements

**FR-1 Reference factories and benchmark specs.**
- `reference-factories/` holds one benchmark manifest and one benchmark L0 spec per supported profile (`batch-elt`, `rag-agent`), regenerated from the blueprint under test with real `copier copy`.
- A profile registry lists supported profiles and reserves entries for `streaming`, `feature-pipeline`, and `ml-training` (Phase 3). The Full tier iterates the registry's enabled profiles.

**FR-2 Fast tier (PR-blocking).**
- Deterministic checks, all required to pass 100%:
  1. Copier render of each benchmark manifest.
  2. `copier update` dry-run against reference factories pinned to the previous version.
  3. OPA checks on manifests, specs, protected paths, and generated governance (reusing Phase 1 checks).
  4. Negative manifest and spec tests: deliberately non-compliant inputs must be rejected.
  5. Hello-pipeline smoke (or retrieval-and-answer smoke for `rag-agent`) in each regenerated factory.
- **Affected-profile detector (Section 8.2 #3):** a deterministic path map.
  - Changes under shared core paths, or declared changes to prompts, model, agent definitions, or the core harness, flag **all enabled profiles**.
  - Changes under a profile-specific overlay path flag only that profile.
  - Unknown or unmapped paths fail safe by flagging all enabled profiles.
- Affected profiles build their benchmark L0 software to staging once; three times when the change touches the model, prompts, agent definitions, or core harness.
- Any deterministic failure, acceptance of a rejected input, or benchmark failure blocks the PR.

**FR-3 Full tier (nightly and pre-release).**
- Every enabled profile is regenerated and builds its benchmark L0 software 3 times.
- Deterministic and negative tests must pass 100%.
- **Non-regressing pass@3:** for each profile, the number of passing runs out of 3 on the candidate must be >= the number on the previous blueprint version.
- **Budget cap:** policy-owned config sets model spend (USD) and CI minutes per Full-tier run. If the projected or actual cost exceeds the cap, the run stops with `blocked_budget` and waits for a policy-owner decision; it never skips profiles.
- The report records per-profile runs, pass counts, cost, and the decision.

**FR-4 Release-candidate gate.**
- A signed Ring 0/Ring 1 release requires: Fast tier passed, Full tier passed on the same candidate digest, budget within cap or policy-owner override recorded, and human platform approval.
- Signing is `unsigned-local` (cosign absent) and marked `simulated`.

**FR-5 Rollout controller and rollback (Section 5.1).**
- Fleet registry assigns each factory a ring: Ring 0 reference, Ring 1 canary, Ring 2 standard, Ring 3 elevated/regulated.
- For each factory in a ring, the controller applies real `copier update` to the candidate version as an upgrade commit (standing in for an upgrade PR) and runs that factory's smoke/gates.
- Promotion Ring N -> Ring N+1 requires: previous ring fully upgraded and green, soak satisfied (configurable consecutive green runs), and for Ring 3 a recorded policy-owner sign-off. Skipping a ring is rejected by OPA.
- Rollback applies `copier update` back to the previous pinned version/digest for the affected rings and verifies lock files match the previous version.

**FR-6 Fleet drift detection (Section 5.1).**
- For each fleet factory, render the pinned blueprint version and compare protected paths: `.factory-lock.yaml`, `.copier-answers.yml`, `REVIEW.md`, `bands.yaml`, `.claude/settings.json`, `.claude/skills/`, `.claude/agents/`, `.github/CODEOWNERS`, `.github/workflows/`, `platform/`, `infra/`, `devcontainer.json`.
- Report: `unauthorized_drift` (hash mismatch), `stale_pin` (pinned version older than the ring's target), `missing_lock` (lock or answers file absent), `lock_mismatch` (`.factory-lock.yaml` and `.copier-answers.yml` disagree).
- Any drift blocks releases from that factory until resolved.

**FR-7 Upward feedback intake (Section 2.3, Contract C).**
- Input schema `phase2/contracts/failure_signature.contract.yaml`: `factory_id`, `observed_at`, and the signature tuple `{blueprint_version, profile, gate_id, failing_check_id, error_class, component}`. Extra free-text fields such as incident prose are rejected.
- Aggregation key is the normalized signature tuple. A draft L2 `intent.md` opens only when the same signature comes from at least 2 distinct `factory_id`s.
- Weekly rate limit (default 3 per ISO week, policy-owned). Above the limit, intents are queued for the next week.
- Every auto-opened intent carries `triage_required: true`; nothing flows into L2 Design without human triage.

**FR-8 OPA policies (new Rego v1 modules, `opa check --strict`).**
- `release.rego`: release-candidate eligibility and budget-cap enforcement.
- `rollout.rego`: ring-promotion ordering, soak, Ring 3 sign-off, rollback target validity.
- `feedback.rego`: signature hygiene (required tuple fields, no free-text payload), threshold, weekly rate limit, triage flag.

**FR-9 Cross-harness verification.**
- `phase2/verify-phase2.sh` runs all Phase 2 tests, Phase 0 `./verify.sh`, and Phase 1 `./phase1/verify-phase1.sh`; writes `reports/verify-phase2-report.json`; exits 0 only if all pass.
- `phase2/VERIFICATION.md` maps each requirement to files, rules, and tests, marking components `real` or `simulated`.

## 4. Non-functional and security requirements

- **NFR-1** Phase 0 and Phase 1 files unchanged; their suites stay green.
- **NFR-2** Deterministic decisions; scripted run outcomes for pass@3 are inputs, never judged by an LLM.
- **NFR-3** Fail closed if OPA, Copier, registry, or policy config is missing.
- **NFR-4** Policy-owned config (budget cap, rate limit, ring rules) cannot be changed by L2 build agents.
- **NFR-5** Real Copier and real OPA for all generation and policy decisions.
- **NFR-6** Local only; no push, no remote creation.

## 5. Acceptance criteria

| ID | Criterion | Proven by |
|---|---|---|
| AC-1 | Valid candidate passes Fast tier; broken blueprint change blocked | P2-1, N2-1 |
| AC-2 | Affected-profile detector flags all profiles for shared/model/prompt/harness changes and one profile for profile-specific changes | P2-2 |
| AC-3 | Full tier catches pass@3 regression; budget exceedance blocks without skipping profiles | P2-3, N2-2, N2-3 |
| AC-4 | Release candidate without passing Full tier is not eligible | N2-4 |
| AC-5 | Valid release rolls Ring 0 -> 1 -> 2 -> 3 and rolls back to previous version; ring skipping blocked | P2-4, P2-5, N2-5, N2-6 |
| AC-6 | Drift scanner catches protected-path tamper, stale pin, missing lock | P2-6, N2-7, N2-8 |
| AC-7 | Feedback opens triaged L2 intent at >= 2 factories, rejects raw prose, blocks at weekly cap | P2-7, N2-9, N2-10 |
| AC-8 | Phase 0 19/19 and Phase 1 21/21, files untouched | P2-8 |

## 6. Scope

In scope: FR-1 to FR-9 for `batch-elt` and `rag-agent`. Out of scope: Phase 3 profiles, portal, real GitHub/OCI/cluster, real signing, live model runs.

## 7. Flagged concerns

- FC-P2-1 (security-policy-owner): budget cap, rate limit, and Ring 3 sign-off are policy-owned.
- FC-P2-2 (security-policy-owner): upward feedback must not carry raw agent prose.

## 8. Approval

Approver: Michael Parrott (G0 for Phase 2). Approvals are recorded outside this file, bound to the commit SHA of this `spec.md`.
