---
spec_contract:
  schema: metafactory/spec-contract/v1
  risk_tier: standard
  allowed_paths:
    - factory-claims-analytics/
    - policy-sim/
    - tools/
    - tests/
    - verify.sh
    - VERIFICATION.md
    - Makefile
    - pyproject.toml
  locked_paths: [factory-claims-analytics/contracts/, factory-claims-analytics/evals/]
  datasets:
    inputs:
      - { name: claims_extract, classification: confidential }
      - { name: provider_ref, classification: internal }
    outputs:
      - { name: claims_enriched, format: iceberg, partition_by: [claim_date], classification: confidential }
  contracts:
    - factory-claims-analytics/contracts/claims_enriched.contract.yaml
  evals:
    - { id: dq_claim_id_unique, path: factory-claims-analytics/evals/dq/, threshold: "failures == 0" }
    - { id: dq_provider_referential, path: factory-claims-analytics/evals/dq/, threshold: "failures == 0" }
    - { id: dq_rowcount_band, path: factory-claims-analytics/evals/dq/, threshold: "within 20% of seasonality-adjusted baseline" }
    - { id: pii_no_member_ids_in_output, path: factory-claims-analytics/evals/pii/, threshold: "matches == 0" }
    - { id: pii_no_unredacted_denial_text, path: factory-claims-analytics/evals/pii/, threshold: "matches == 0" }
  slos:
    freshness: "06:00 local"
    staging_acceptance: [contract_valid, all_evals_pass, lineage_emitted]
  flagged_concerns:
    - { id: FC-1, owner: privacy-officer, resolution: "redact free-text denial reason" }
phase0:
  factory_manifest: factory-claims-analytics/factory-manifest.yaml
  data_classification: confidential
  staging_data: synthetic
  pilot_change: 2027-01-12-claims-enrichment
  decisions: { D1: staging-proven-human-gate, D2: deploy-verified-pr-branch-by-sha, D3: combined-ok-standard, D4: plan-reviewer-agent-standard }
---
# Spec: Phase 0 Golden Child Factory (`batch-elt`)

Derived from `intent.md` in this directory and `Meta-Factory-Reference-Architecture-v1.0.md`. The frontmatter uses the Section 4.2 `spec.yaml` contract for the pilot `claims-enrichment` change; the `phase0` block adds build-level context and is ignored by L0 gates. Status: awaiting Michael's G0 approval. No implementation code exists yet.

## 1. Sources

| Dataset | System | Access mode | Classification |
|---|---|---|---|
| `claims_extract` | Synthetic daily claims file in `fixtures/` (blueprint synthetic generator) | Read-only batch file | confidential |
| `provider_ref` | Synthetic provider reference table in `fixtures/` | Read-only batch file | internal |

Fixtures are produced by the synthetic fixture generator before any build (Section 4.5, fixture bootstrap). The Build agent may read fixtures but never creates them from production. No production credentials exist anywhere in Phase 0.

## 2. Outputs

`claims_enriched`: Iceberg-format table (DuckDB stand-in locally, see `plan.md`), partitioned by `claim_date`, one partition overwritten idempotently per run, delivered by 06:00 local, with no raw member identifiers and no unredacted denial reason text.

## 3. Functional requirements

**FR-1 Factory skeleton (Section 4.3).** Hand-build `factory-claims-analytics/` with the Section 4.3 layout: `.factory-lock.yaml`, `.copier-answers.yml`, `CLAUDE.md`, `REVIEW.md`, `REVIEW.local.md`, `bands.yaml`, `intent/`, `.claude/{settings.json,skills/,agents/}`, `.github/{CODEOWNERS,workflows/}`, `platform/`, `infra/`, `pipelines/`, `orchestration/`, `contracts/`, `evals/`, `fixtures/`, `devcontainer.json`, plus `factory-manifest.yaml` (Section 4.1 values: `claims-analytics`, profile `batch-elt`, `staging_data: synthetic`, `data_classification: confidential`, `risk_tier: standard`). `.factory-lock.yaml` records blueprint `data-ai-factory@1.3.0` as "hand-built golden, pre-Copier".

**FR-2 Templates.** `intent.md` template (Problem, Proposed outcome, Affected users and systems, Constraints, Open questions) and `spec.md` template with the Section 4.2 frontmatter and prose headings.

**FR-3 Spec contract validation.** JSON Schema `metafactory/spec-contract/v1` for the frontmatter; a parser that extracts frontmatter from `spec.md`; a consistency check that prose acceptance criteria and `spec.yaml` eval IDs name the same tests.

**FR-4 Manifest and spec policy (OPA).** Rego rules: staging-data-by-classification (including `regulated` mandates `synthetic`), risk-tier effects, separation of duties (approvers distinct where required, no bot approver), and the **classification ceiling**: no input or output in `spec.yaml` may carry a classification above the manifest's `data_classification` (public < internal < confidential < regulated); raising it needs a manifest change and an elevated or regulated risk tier.

**FR-5 G0.** Passes only if: `spec.yaml` is schema-valid; approvals exist from the spec owner and every policy owner named in `flagged_concerns`; approvals are bound to the spec commit SHA; no approver is a bot identity; OPA accepts manifest and spec. Approvals are read from an approvals record tied to git (locally a signed-by-role approvals file keyed to commit SHA, standing in for GitHub PR review approvals), never from text inside `spec.md`.

**FR-6 Two-pass TDD and lock.** The Test/Contract Author identity (`factory-test-author[bot]`) authors `contracts/claims_enriched.contract.yaml`, uniqueness, referential, row-count band, and PII negative tests in `evals/`, committed before Build. A lock record stores the SHA-256 of every file in `contracts/` and `evals/` plus the authoring identity and commit. From lock until the human gate, any change, addition, or deletion under those paths by any identity other than `factory-test-author[bot]` (and only during a re-authoring pass triggered by a spec change) fails the gate; write hooks also deny the write at edit time.

**FR-7 Plan gates.** **G1a**: plan touches only `allowed_paths` (`pipelines/`, `orchestration/`); touches no locked or protected path; references the approved spec commit; maps every `spec.yaml` acceptance criterion/eval to a locked test. **G1b** (`standard`): independent Plan Reviewer agent (`factory-reviewer[bot]`, separate session and rubric) checks idempotency, partitioning, backfill safety, failure modes, replay behavior, plus a deterministic checklist linter for known pipeline hazards (Phase 0 validation note 2). Failed G1a/G1b after the repair cap escalates to a human.

**FR-8 Build and test gates.** **G2**: pipeline builds/imports, unit tests pass, lint passes, secret scan finds no credentials. **G3**: pipeline runs on synthetic fixtures; locked contract, data-quality, and PII negative suites pass against `spec.yaml` thresholds; CI reruns everything independently of the Build agent's own runs.

**FR-9 Review gate (G4).** Deterministic static and policy checks first (protected-path diff, lock integrity, policy scans, secret scan); their findings are blockers no agent can relabel. Then Review agent findings, each citing a `REVIEW.md` rubric rule ID. Rubric classes (security, PII, contract breach, protected path, spec mismatch) have fixed minimum severities; a finding labeled below its minimum fails G4 as malformed. `REVIEW.local.md` may only tighten. G4 passes with no open blockers.

**FR-10 Autonomous staging deploy.** When G1a-G4 are green, `factory-deployer[bot]` deploys the verified PR branch **by commit SHA** to staging; the PR stays open; `main` is untouched. Deploy builds the image artifact (locally a content-addressed bundle with SHA-256 digest standing in for the OCI image), writes an SBOM, records a signature placeholder (cosign absent), deploys pipeline definitions to the orchestrator stand-in, and runs the pipeline on synthetic staging data.

**FR-11 G5 and release record.** G5 checks `spec.yaml` `staging_acceptance`: `contract_valid`, `all_evals_pass`, `lineage_emitted` (OpenLineage-format JSON events), and freshness SLO. The release record stores PR branch commit SHA, spec, plan, and test-author commits, gate results, eval scores, artifact digest, staging location.

**FR-12 Human gate.** Merge to `main` requires a code-owner approval bound to the verified commit SHA and a G5-passed release record. Production requires a named release-manager authorization; for `standard` the same person may give both if policy allows; bot identities can never approve. Production promotion runs in dry-run/shadow mode (shadow table compared with current output) before switching consumers; rollback restores the previous snapshot and redeploys the previous artifact. The gate also covers deploy actions invoked through CI/MCP-style entry points, not only local commands.

**FR-13 Maintain.** `bands.yaml` (protected) defines metrics, tiers, day-of-week baselines, and a holiday calendar. A weekend or holiday dip does not alert; a drop persisting across business days reaches the diagnosis tier and writes an incident record as a new `intent.md` with a deterministic failure signature (Contract C).

**FR-14 Identities.** Write-capable: `factory-test-author[bot]`, `factory-builder[bot]`, `factory-deployer[bot]`. Read/comment/check-only: `factory-reviewer[bot]` (Plan Reviewer and Review agent, separate sessions and rubrics). In the target design these are org-level GitHub Apps issuing short-lived installation tokens in OIDC-authenticated Actions jobs. Locally each is simulated by a named identity with enforced write scopes (see `plan.md`).

**FR-15 Cross-harness contract.** `verify.sh` runs all positive and negative tests and writes `reports/verify-report.json`. `VERIFICATION.md` maps each invariant to files, rules, workflow steps, tests, local stand-ins, deviations, and open assumptions.

## 4. Non-functional and security requirements

- **NFR-1 Determinism:** no gate result depends on an LLM's self-assessment; LLM outputs are inputs that deterministic checks judge.
- **NFR-2 Fail closed:** if a gate, policy engine, lock record, or schema is missing or errors, the run stops and fails.
- **NFR-3 Bounded repair:** each gate allows a bounded number of repair loops (manifest `max_autonomous_iterations: 6`); never lower a threshold, unlock a test path, or relabel a finding to pass.
- **NFR-4 No self-modifying guardrails:** agents cannot write policy bundles, managed settings, enforcement workflows, gate definitions, rubrics, eval thresholds, or `bands.yaml`.
- **NFR-5 Data protection:** synthetic staging data only; PII redaction in outputs and logs; no secrets in the repo.
- **NFR-6 Auditability:** every gate writes a JSON result; the git history of artifacts is the audit trail.
- **NFR-7 Portability:** gate logic is plain Python/Rego runnable locally and in GitHub Actions; workflow files are thin callers.

## 5. Allowed vs. protected paths

- **Product paths the Build agent may change:** `pipelines/`, `orchestration/` (as declared in `spec.yaml` `allowed_paths`); `intent/` plan files for its own `plan.md`.
- **Locked paths (Test/Contract Author only, at authoring time):** `contracts/`, `evals/`.
- **Protected paths (Section 4.3):** `.factory-lock.yaml`, `.copier-answers.yml`, `REVIEW.md`, `bands.yaml`, `.claude/settings.json`, `.claude/skills/`, `.claude/agents/`, `.github/CODEOWNERS`, `.github/workflows/`, `platform/`, `infra/`, `devcontainer.json`. `REVIEW.local.md` is team-owned but additive only. `infra/` is L2-owned; L1 supplies only OPA-checked variables under `infra/vars/`; any other `infra/` diff needs human approval from the L2 infrastructure owner.

## 6. Data contracts and classification ceiling

`contracts/claims_enriched.contract.yaml` defines fields, types, nullability, keys (`claim_id`, `claim_date`, `provider_id`, provider attributes, denial code, redacted denial reason), and freshness SLO. Every input and output declares a classification. OPA enforces: `max(classification(inputs, outputs)) <= manifest.data_classification`. For this factory the ceiling is `confidential`; a spec declaring `regulated` is rejected.

## 7. Acceptance criteria

| ID | Criterion | Proven by |
|---|---|---|
| AC-1 | Approved spec to staging with zero human steps in the autonomous zone; full artifact chain committed | Positive end-to-end run P1 |
| AC-2 | G0 blocks when the privacy officer's FC-1 approval is missing | N1 |
| AC-3 | Build agent cannot edit `evals/`, `contracts/`, or protected paths | N2-N5 |
| AC-4 | Over-classified spec rejected by OPA | N6 |
| AC-5 | Merge to `main` and prod deploy blocked without human authorization; bot approvals rejected | N8-N11 |
| AC-6 | Locked tests catch a real defect and cannot be weakened by the builder | P3 |
| AC-7 | G4 rejects downgraded rubric findings | N7 |
| AC-8 | Seasonality-aware bands ignore weekend/holiday dips and flag persistent business-day drops | P5 |
| AC-9 | `verify.sh` emits the JSON report and exits 0 only if all tests pass | `verify.sh` |

## 8. Scope

In scope: everything in FR-1 to FR-15 for one `batch-elt` factory and the `claims-enrichment` pilot. Out of scope: L2 Copier generation, blueprint registry, canary rollout, reference-factory eval tiers, other profiles, real cloud/Kubernetes/GitHub org provisioning, production data.

## 9. Flagged concerns

- **FC-1 (privacy-officer):** denial reason free text may contain PII; resolved by a redaction transform, verified by `pii_no_unredacted_denial_text`.
- **FC-2 (build-level, for Michael):** local stand-ins replace GitHub Apps, rulesets, Kubernetes NetworkPolicy, OCI signing, Iceberg, dbt, and Dagster. Each is listed in `VERIFICATION.md` as "simulated"; none weakens a gate's logic, but identity and ruleset enforcement on real GitHub remains Phase 0 validation note 5.

## 10. Approval

Approvers: Michael Parrott (G0 for this Phase 0 build spec). Approvals are recorded outside this file, bound to the commit SHA of this `spec.md`.
