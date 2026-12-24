# Intent: Phase 0 Golden Child Factory (`batch-elt`)

| | |
|---|---|
| Level | L2-side build of the first L1 child factory (hand-built; no Copier yet) |
| Target directory | `/workspace/meta-factory/phase0-golden-factory/` |
| Governing blueprint | `/workspace/meta-factory/Meta-Factory-Reference-Architecture-v1.0.md` (Sections 3, 4, 5, 7, 8) |
| Methodology | Anthropic AI-native SDLC: Plan (`intent.md`) -> Design (`spec.md` + `spec.yaml`) -> Build (`plan.md`, diff) -> Test -> Deploy -> Maintain |
| Status | Plan-mode / G0 checkpoint. No implementation code written. Awaiting Michael's approval |
| Date | December 24, 2026 |
| Risk tier | `standard` factory, `data_classification: confidential`, `staging_data: synthetic` |

## Problem

The Meta-Factory Reference Architecture v1.0 defines how an L1 child factory turns a human-approved `spec.md` into working, tested, staging-deployed data pipelines and AI/ML workflows with no human step in between, and how one human gate after staging protects `main` and production. None of it has been built. Before investing in the L2 layer (Copier blueprint generator, blueprint registry, policy repo, reference-factory evals, canary fleet), we need proof that the L1 loop itself works and that its guardrails actually hold: that tests written by a separate agent cannot be edited by the build agent, that policy rejects over-classified data, and that nothing reaches `main` or production without a named human.

## Proposed outcome

Hand-build one golden child factory, `factory-claims-analytics` (profile `batch-elt`), exactly as Section 4.3 lays it out, and run the Section 4.5 `claims-enrichment` walkthrough through it on this box:

1. A product owner accepts `intent.md`; an agent-drafted `spec.md` with `spec.yaml` frontmatter is approved by the spec owner and every policy owner named on a flagged concern (the privacy officer for FC-1).
2. **G0** verifies those approvals and the `spec.yaml` schema, then starts the autonomous zone.
3. A separate **Test/Contract Author** (`factory-test-author[bot]`) writes `contracts/` and `evals/` from the spec only; both are locked read-only for Build and Fix.
4. The **Build agent** (`factory-builder[bot]`) writes `plan.md`; **G1a** checks scope and traceability deterministically; **G1b** is an independent Plan Reviewer (`factory-reviewer[bot]`) for this `standard` tier.
5. The Build agent implements; **G2** (build, unit tests, lint, secret scan) and **G3** (locked contract, data-quality, and PII negative suites on synthetic fixtures) run.
6. **G4**: deterministic static/policy checks, then Review agent (`factory-reviewer[bot]`, separate session) against the `REVIEW.md` rubric.
7. **Autonomous staging deploy** of the verified PR branch by commit SHA (`factory-deployer[bot]`, D2 default); the PR stays open.
8. **G5** staging acceptance against `spec.yaml`; release record written.
9. **Human gate**: code-owner approval to merge to `main`, named release-manager authorization for production (combinable for `standard`, D3), with shadow-mode promotion and Iceberg snapshot-style rollback.
10. **Maintain**: seasonality- and business-day-aware `bands.yaml` detector writes an incident record as a new `intent.md`.

The full artifact chain (Contract B, Section 2.3) is committed, and a deterministic `verify.sh` plus `VERIFICATION.md` let a second harness audit every invariant.

## Affected users and systems

- **Michael Parrott / Breakthru Ventures:** approves this checkpoint at G0 and reviews the Phase 0 evidence.
- **Pilot domain roles (simulated locally):** `claims-product-owner` (spec owner), `privacy-officer` (policy owner for FC-1), `claims-analytics-engineers` (code owners), `claims-release-manager`.
- **Second AI harness (Claude Code):** will compare its own plan-mode output with these artifacts and audit the build via `verify.sh` and `VERIFICATION.md`.
- **Later L2:** the golden factory becomes the first reference factory if L2 is justified (Section 1.4).

## Constraints

- **Non-goals for Phase 0:** no L2 Copier blueprint generator or `copier update` flow; no blueprint OCI registry, signing of blueprints, or canary rings; no `rag-agent` or other second profile; no `meta-factory-policy` repository provisioning; no real Kubernetes cluster, cloud account, or GitHub organization setup; no production data of any kind.
- **Local simulation boundary:** this box has no Docker, Kubernetes, OpenTofu, dbt, Dagster, or OPA server-side CI. The plan proposes lightweight local stand-ins (DuckDB for the Iceberg table store, plain Python/SQL for dbt models, a Python asset runner for Dagster, a local git remote and identity simulation for GitHub Apps and rulesets) and records each stand-in in `VERIFICATION.md`.
- **Decisions assumed at v1.0 defaults** unless Michael changes them: D1 human gate after staging; D2 deploy from verified PR branch by commit SHA; D3 combined approvals allowed for `standard`; D4 independent Plan Reviewer agent for `standard`; D5 GitHub control plane; D6 Kubernetes runtime (simulated); D7 Claude via ZDR + DLP gateway (agent steps replayed from committed transcripts locally).
- **Agent steps:** live LLM calls are not required for the deterministic proof. Each agent role is driven by a committed, replayable output (or a live Claude session when available), but every gate that judges that output is deterministic code.
- Lean usage: build only what the exit criteria need.

## Exit criteria (Section 7, Phase 0, plus cross-harness checks)

1. One real pipeline (`claims-enrichment`) goes from approved `spec.md`/`spec.yaml` to staging with **zero human steps** inside the autonomous zone, with the full artifact chain committed.
2. A negative test proves the Build agent is **blocked from editing `evals/`, `contracts/`, or any protected path**.
3. A negative test proves an **over-classified spec is rejected by OPA** (classification ceiling).
4. **Merge to `main` and production deploy block** without human code-owner / release-manager authorization.
5. `verify.sh` exits 0 and writes a machine-readable JSON report in which every positive and negative test passes; `VERIFICATION.md` maps each invariant to files, rules, and tests.
6. A human reviewer (Michael) confirms the evidence is sufficient.

## Open questions

- Q1: Approve the local stand-ins in `plan.md` (DuckDB, Python asset runner, simulated identities), or require installing heavier tooling (dbt, Dagster) for Phase 0?
- Q2: Should Phase 0 also exercise live Claude sessions for the agent roles, or is replayed, committed agent output acceptable for the deterministic proof?
- Q3: Confirm D1-D4 defaults before Build starts (they shape gate placement and G1b).
