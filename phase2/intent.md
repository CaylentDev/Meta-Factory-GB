# Intent: Phase 2 Reference Evals and Canary Fleet

| | |
|---|---|
| Level | L2 Meta-Factory (making blueprint changes safe across a fleet of L1 child factories) |
| Target directory | `/workspace/meta-factory/phase0-golden-factory/phase2/` (artifacts); Phase 2 code proposed under `l2/evals/`, `l2/rollout/`, `l2/drift/`, `l2/feedback/` and new Rego modules in `policy-sim/rego/` |
| Governing blueprint | `../Meta-Factory-Reference-Architecture-v1.0.md` (Sections 2.3, 5.1, 5.4, 5.5, 7, 8.2) |
| Baseline | Phase 1 pushed to `CaylentDev/Meta-Factory-GB` `main` at `c9d095d`; Phase 0 `./verify.sh` 19/19; Phase 1 `./phase1/verify-phase1.sh` 21/21 |
| Methodology | Anthropic AI-native SDLC at L2: Plan (`intent.md`) -> Design (`spec.md` + `spec.yaml`) -> Build (`plan.md`, diff) -> Test -> Deploy -> Maintain. L2 keeps the playbook's order: blueprint releases need human platform approval (Section 3.1) |
| Status | Plan-mode / G0 checkpoint. No Phase 2 code written. Awaiting Michael's approval |
| Date | December 25, 2026 |

## Problem

Phase 1 turned the golden `batch-elt` factory into a Copier blueprint that stamps `batch-elt` and `rag-agent` child factories. A single blueprint change (template, module, workflow, agent settings, model, or prompt) now reaches every child factory stamped from it, and each weakened child can ship flawed L0 software. Phase 1 checks one factory at stamping time. It does not yet answer whether an L2 change keeps every profile working, whether a release should roll out gradually, whether factories have drifted from their pinned blueprint, or how recurring L1 failures should reach L2 without prompt-injection or alert-storm risk.

## Proposed outcome

Phase 2 adds the Section 5.4-5.5 governance loop around L2 changes:

1. **Tiered reference-factory regression evals.**
   - **Fast tier (PR-blocking, target about 10-15 minutes):** 100% deterministic checks (Copier render of each benchmark manifest, `copier update` dry-run against factories pinned to the previous version, OPA checks, negative manifest/spec tests, hello-pipeline smoke) plus an affected-profile benchmark. The deterministic affected-profile detector (Section 8.2 #3) flags **all supported profiles** when shared core, prompts, model, agent definitions, or the core harness change, and only the matching profile for profile-specific paths. Affected profiles run once, or three times when the change touches the model, prompts, agent definitions, or core harness.
   - **Full tier (nightly and pre-release):** all supported profiles (`batch-elt`, `rag-agent`, with a profile registry so Phase 3's `streaming`, `feature-pipeline`, and `ml-training` plug in) regenerated and each building its benchmark L0 software 3 times. Deterministic and negative tests must pass 100%; agent builds must show **non-regressing pass@3** per profile against the previous blueprint version; a policy-owned **eval budget cap** (model spend + CI minutes) blocks the release for a policy-owner decision instead of skipping profiles.
   - A signed Ring 0/Ring 1 release requires a passing Full-tier run on the release candidate.
2. **Canary rollout controller and rollback.** Cohorts: Ring 0 reference factories -> Ring 1 canary (one or two internal, low-risk factories) -> Ring 2 standard -> Ring 3 elevated/regulated. Upgrades arrive as `copier update` upgrade commits/PRs per cohort, never pushes. Promotion requires a soak with no regressions; Ring 3 also requires policy-owner sign-off. Rollback is an upgrade back to the previous pinned blueprint version.
3. **Fleet drift detection.** A scanner compares each fleet factory's `.factory-lock.yaml`, `.copier-answers.yml`, and protected-path hashes against its pinned blueprint version, reporting stale pins, unauthorized protected-path edits, and missing lock files. Drift blocks releases from that factory until resolved.
4. **Hardened L1 -> L2 upward feedback intake (Contract C).** Intake accepts only deterministic failure signatures (`{blueprint_version, profile, gate_id, failing_check_id, error_class, component}`), never raw agent-written incident prose. A draft L2 `intent.md` opens only when the same signature appears in at least 2 distinct child factories. A policy-owned weekly rate limit (default 3) applies, and every auto-opened intent is marked `triage_required: true`.

## Affected users and systems

- **Michael Parrott / Breakthru Ventures:** approves this checkpoint at G0 and reviews Phase 2 evidence.
- **Platform team (L2):** owns the eval harness, rollout controller, and drift scanner.
- **Policy owners (Security/compliance):** own the eval budget cap, weekly feedback rate limit, and Ring 3 sign-off.
- **Fleet child factories (simulated locally):** reference factories (Ring 0), canaries (Ring 1), standard (Ring 2), regulated (Ring 3).
- **Second AI harness:** audits Phase 2 through `phase2/verify-phase2.sh` and `phase2/VERIFICATION.md`.

## Constraints

- **Phase 0 and Phase 1 are frozen:** no edits to existing files. Phase 2 only adds files, including new Rego modules beside existing ones.
- **Non-goals:** no Phase 3 profiles (only registry hooks), no developer portal, no real GitHub org, OCI registry, cluster, or cloud; no real model calls; no real signing.
- **Local tooling:** Copier 9.19.2, OPA 1.23.3, pytest, PyYAML, jsonschema, and DuckDB are already installed. No new packages are expected.
- **Agent nondeterminism:** with replayed deterministic agent outputs, pass@3 is exercised with scripted per-run outcomes (for example a fixture that fails a set number of runs), which proves the gating logic but not real model variance.

## Exit criteria (v1.0 Section 7, Phase 2, plus cross-harness checks)

1. A deliberately broken blueprint change is blocked by the Fast tier.
2. A statistical regression is caught by the Full tier; a budget-cap exceedance blocks release without skipping profiles.
3. A good change rolls Ring 0 -> Ring 1 -> Ring 2 -> Ring 3 and can be rolled back by pinning the previous version; skipping rings is blocked.
4. The drift scanner catches unauthorized protected-path tampering and stale pins.
5. Upward feedback aggregates the same deterministic signature from 2+ factories into a human-triaged L2 `intent.md`, rejects raw prose, and stops at the weekly cap.
6. `phase2/verify-phase2.sh` exits 0 with every test passing; Phase 0 (19/19) and Phase 1 (21/21) remain green and untouched.

## Open questions

- Q1: Eval budget cap values for the Full tier (model spend in USD and CI minutes per run). Proposed: policy-owned config with placeholder values, since local runs cost $0 in model spend.
- Q2: Soak period definition locally. Proposed: a configurable count of consecutive green eval/gate runs per ring (default 1 locally), standing in for elapsed soak time.
- Q3: Fleet threshold for opening an L2 intent. Proposed: the same signature in >= 2 distinct child factories (Section 2.3).
- Q4: Weekly rate limit. Proposed: 3 auto-opened L2 intents per ISO week, overflow queued for the next week.
- Q5: Should pass@3 use scripted per-run outcomes (proposed, deterministic) or repeated live agent runs?
