---
spec_contract:
  schema: metafactory/spec-contract/v1
  risk_tier: standard
  allowed_paths:
    - l2/
    - policy-sim/
    - phase1/
    - pyproject.toml
  locked_paths: [phase1/evals/, phase1/contracts/]
  datasets:
    inputs:
      - { name: factory_manifest, classification: internal }
      - { name: blueprint_core, classification: internal }
      - { name: profile_overlays, classification: internal }
    outputs:
      - { name: generated_child_factory, format: git-repo, partition_by: [profile], classification: internal }
      - { name: provisioning_record, format: json, partition_by: [factory], classification: internal }
  contracts:
    - phase1/contracts/generated_factory.contract.yaml
  evals:
    - { id: gen_batch_elt_equivalent_to_golden, path: phase1/evals/generation/, threshold: "differences == 0 except documented" }
    - { id: gen_rag_agent_smoke, path: phase1/evals/generation/, threshold: "failures == 0" }
    - { id: manifest_negative_reject_all, path: phase1/evals/policy/, threshold: "rejected == all_negative_cases" }
    - { id: protected_paths_both_profiles, path: phase1/evals/policy/, threshold: "escapes == 0" }
    - { id: staging_no_prod_route, path: phase1/evals/network/, threshold: "violations == 0" }
    - { id: gateway_zdr_dlp_enforced, path: phase1/evals/gateway/, threshold: "violations == 0" }
    - { id: copier_update_preserves_l1, path: phase1/evals/upgrade/, threshold: "l1_files_lost == 0" }
    - { id: phase0_regression_19_of_19, path: phase1/evals/regression/, threshold: "passed == 19 and failed == 0" }
  slos:
    freshness: "n/a (build-time generation)"
    staging_acceptance: [contract_valid, all_evals_pass, lineage_emitted]
  flagged_concerns:
    - { id: FC-P1-1, owner: security-policy-owner, resolution: "policy bundle, enforcement workflows, and rulesets owned by policy-sim (meta-factory-policy stand-in); blueprint builder cannot weaken them" }
    - { id: FC-P1-2, owner: privacy-officer, resolution: "rag-agent retrieval context and answers pass PII/DLP checks; confidential/regulated factories require ZDR + DLP gateway" }
phase1:
  baseline_commit: "42befe4"
  profiles: [batch-elt, rag-agent]
  blueprint: { name: data-ai-factory, version_from: "1.3.0", version_to: "1.4.0" }
  scaffolder: copier
  decisions: { D1: staging-proven-human-gate, D2: deploy-verified-pr-branch-by-sha, D3: combined-ok-standard, D4: plan-reviewer-agent-standard }
---
# Spec: Phase 1 L2 Blueprint Generator and Policy Engine

Derived from `phase1/intent.md` and `Meta-Factory-Reference-Architecture-v1.0.md` Sections 2, 4, 5, 7, 8. The frontmatter reuses the Section 4.2 `spec.yaml` contract shape for the L2 build; the `phase1` block adds build context. Status: awaiting Michael's G0 approval. No Phase 1 implementation code exists.

## 1. Sources

| Source | Description | Classification |
|---|---|---|
| `factory-manifest.yaml` | Team/domain requirements (Section 4.1), one per child factory | internal |
| `factory-claims-analytics/` | Phase 0 golden `batch-elt` factory; source of truth for the core and `batch-elt` overlay | internal |
| Profile overlays | `batch-elt` and `rag-agent` differences | internal |

## 2. Outputs

- Generated child factory repositories (`factory-<team>-<domain>`) with the Section 4.3 layout, pinned `.factory-lock.yaml` and `.copier-answers.yml`.
- Provisioning records: policy report, SBOM, digests, signature/provenance manifest, smoke-test result (Contract A, Section 2.3).

## 3. Functional requirements

**FR-1 Manifest schema and OPA validation (Sections 4.1, 5.2).**
- JSON Schema `metafactory/factory-manifest/v1` (Phase 0 schema reused unchanged) for structure.
- Real OPA rules, added as new Rego modules so Phase 0 rules stay byte-identical:
  - Profile must be in the blueprint's supported menu for this version: `batch-elt`, `rag-agent`. `streaming`, `feature-pipeline`, and `ml-training` are valid v1.0 names but not yet available, so they are rejected with a clear rule ID.
  - Modules must come from the profile's bounded module menu.
  - Staging data by classification: `public`/`internal` may use `synthetic` or `masked`; `confidential` defaults to `synthetic`, `masked` only with a data-owner-approved masking standard; **`regulated` mandates `synthetic`** unless a recorded policy-owner exception and active ZDR endpoint exist (Phase 0 `MANIFEST-001` semantics).
  - Separation of duties: no bot approvers; `elevated`/`regulated` need distinct code owner and release manager; **missing or empty `policy_owners` is rejected**.
  - Classification ceiling: a spec's inputs and outputs may not exceed the manifest's `data_classification` (Phase 0 `SPEC-001`/`SPEC-002`, applied unchanged to both profiles).
- Validation fails closed if the schema or OPA binary is missing.

**FR-2 Copier blueprint (Sections 2.1, 4.3, 5.1, 6).**
- `l2/blueprint/` is a Copier template (`copier.yml`) with a shared core and profile overlays selected by the manifest's `domain_profile`.
- The core contains the Section 4.3 layout shared by all profiles: lock files, `CLAUDE.md`, `REVIEW.md`, `bands.yaml`, `.claude/`, `.github/`, `platform/`, `infra/`, `contracts/`, `evals/`, `fixtures/`, `devcontainer.json`.
- The `batch-elt` overlay reproduces Phase 0's golden factory content.
- The `rag-agent` overlay adds:
  - `pipelines/rag/`: document ingestion, chunking, embedding/indexing (local deterministic stand-in), retrieval, and answer generation with citations.
  - `orchestration/`: an asset graph for index build and query serving.
  - `evals/rag/`: retrieval recall, answer faithfulness/groundedness, and citation accuracy, each with a threshold in `spec.yaml`.
  - `evals/pii/`: PII/DLP checks on retrieved context, answers, and logs.
  - Model/prompt version record (MLflow-compatible JSON stand-in).
  - `spec.yaml` additions for eval sets, thresholds, and cost/latency budget.
- `copier copy` (Day 1) writes `.copier-answers.yml`; the generator writes `.factory-lock.yaml` with blueprint name, version, and SHA-256 digest of the template.
- `copier update` (Day 2+) applies a blueprint upgrade from version 1.3.0 to 1.4.0 as a PR-style change in a pinned child factory: L1-owned files (`pipelines/`, `orchestration/`, `intent/`, `REVIEW.local.md`) are preserved; protected files are regenerated from the new blueprint; `contracts/` and `evals/` are not modified by the upgrade. Conflicts are reported, never silently resolved.
- `copier update` dry-run reports the upgrade diff without writing.

**FR-3 Policy bundle, enforcement workflows, org rulesets (Sections 2.4, 5.2).**
- `policy-sim/` gains: a versioned policy bundle (`policy-sim/bundle/`), reusable enforcement workflows under `policy-sim/workflows/` (gates G0-G5, policy scans, signature checks), and Org Rulesets definitions under `policy-sim/rulesets/`.
- Child factories carry thin workflow callers pinned by commit SHA (as in Phase 0) to those enforcement workflows.
- Rulesets and CODEOWNERS protect: `.factory-lock.yaml`, `.copier-answers.yml`, `REVIEW.md`, `bands.yaml`, `.claude/settings.json`, `.claude/skills/`, `.claude/agents/`, `.github/CODEOWNERS`, `.github/workflows/`, `platform/`, `infra/`, `devcontainer.json`. `REVIEW.local.md` is additive only; `infra/` outside `infra/vars/` needs human L2 infra approval.
- A deterministic check confirms that the protected-path list in the rulesets, CODEOWNERS, and `paths.rego` agree.
- Enforcement workflow files are checked to be pinned by 40-character commit SHA, never a tag or branch.

**FR-4 OpenTofu provisioning and staging isolation (Sections 4.3, 5.2).**
- `l2/infra/modules/child-factory/` OpenTofu (`.tf`) templates: repository settings, environments (`staging`, `production` gated), OIDC trust for CI identities, staging storage/compute, staging network isolation, synthetic fixture generator, secret references.
- Kubernetes `NetworkPolicy` manifests: default-deny egress for staging agent pods and jobs, allow-list only to staging stores and the model gateway; no route to production namespaces or production CIDRs.
- Static validation: render templates to JSON (via `tofu show -json` if `tofu` is installed, otherwise a deterministic template renderer), then OPA rejects any egress rule that reaches a production namespace, CIDR, or data-store label, and any staging config missing default-deny.
- `tofu` and a cluster are not installed locally; rendering and checks are static and marked `simulated` for apply.

**FR-5 Gateway ZDR/DLP and log redaction (Section 5.2).**
- Model gateway config (`l2/gateway/model-gateway.yaml`): provider endpoint, `zero_data_retention`, DLP/PII scrubbing middleware for prompts, tool results, and attachments.
- OPA rejects a gateway config for a `confidential` or `regulated` factory when ZDR is off or DLP scrubbing is disabled.
- Runner stdout/log redaction from Phase 0 (`redact.py`) is included in both generated profiles, and the `rag-agent` profile applies it to retrieved context and answers.

**FR-6 Supply-chain integrity (Section 5.3).**
- CycloneDX SBOM JSON for each generated child factory, listing files with SHA-256 digests.
- Signing/provenance manifest scaffold: artifact digest, builder identity, SLSA v1.2 provenance predicate shape. `cosign` is not installed, so signatures are recorded as `unsigned-local` and marked `simulated`.

**FR-7 Provisioning record and handover (Contract A).**
- For each generated factory: skeleton present, lock files pinned, protected-path rules present, thin SHA-pinned workflow callers, staging provisioned (static), hello smoke test passed, policy report and SBOM attached.

**FR-8 Cross-harness verification.**
- `phase1/verify-phase1.sh` runs all Phase 1 positive and negative tests, runs Phase 0 `./verify.sh`, writes `phase1/reports/verify-phase1-report.json`, and exits 0 only if everything passes.
- `phase1/VERIFICATION.md` maps each requirement to files, rules, and tests, marking each component `real` or `simulated`.

## 4. Non-functional and security requirements

- **NFR-1 Phase 0 untouched:** Phase 0 files are not modified; `./verify.sh` still passes 19/19.
- **NFR-2 Determinism:** generation from the same manifest and blueprint version yields identical output (fixed timestamps where templates would embed them).
- **NFR-3 Fail closed:** missing Copier, OPA, schema, or template fails the run.
- **NFR-4 No self-modifying guardrails:** the generator never writes policy bundles, enforcement workflows, or rulesets into child-owned locations where L1 could change them.
- **NFR-5 Real policy engine:** all policy decisions use `tools/bin/opa` (Phase 0 static binary, OPA 1.23.3).
- **NFR-6 Local only:** no GitHub remote creation or push; no cloud resources.

## 5. Allowed vs. protected paths (for the Phase 1 build itself)

- Build may add under `l2/`, `phase1/`, and new files under `policy-sim/`.
- Must not modify Phase 0 files listed in `intent.md` constraints.
- Generated child factories inherit the Section 4.3 protected paths.

## 6. Acceptance criteria

| ID | Criterion | Proven by |
|---|---|---|
| AC-1 | `batch-elt` factory generated by `copier copy`, equivalent to golden factory, smoke + SBOM + policy report present | P1-1 |
| AC-2 | `rag-agent` factory generated by `copier copy`, retrieval/answer smoke passes with eval thresholds and PII checks | P1-2 |
| AC-3 | `copier update` 1.3.0 -> 1.4.0 preserves L1 files and keeps locked/protected files consistent; dry-run writes nothing | P1-3 |
| AC-4 | Non-compliant manifests rejected (`regulated` + `masked`, unavailable/unknown profile, missing policy owners, bot approver, module outside menu) | N1-1..N1-5 |
| AC-5 | Protected paths and `infra/` checks hold in both generated profiles | N1-6, N1-7 |
| AC-6 | NetworkPolicy/egress allowing production route rejected; isolated config passes | P1-4, N1-8 |
| AC-7 | Gateway config without ZDR or DLP rejected for `confidential`/`regulated` | P1-5, N1-9 |
| AC-8 | Unpinned enforcement workflow reference or ruleset/CODEOWNERS/Rego mismatch detected | N1-10, N1-11 |
| AC-9 | Phase 0 `./verify.sh` passes 19/19 untouched | P1-6 |

## 7. Scope

In scope: FR-1 to FR-8 for `batch-elt` and `rag-agent`. Out of scope: Phase 2 eval tiers, rollout controller, rings, drift detection, other profiles, real GitHub org/cluster/cloud, real signing.

## 8. Flagged concerns

- FC-P1-1 (security-policy-owner): policy ownership split; resolved by keeping enforcement assets under `policy-sim/` and checking that blueprint code cannot alter them.
- FC-P1-2 (privacy-officer): RAG retrieval can surface PII; resolved with PII/DLP checks on context, answers, and logs, and ZDR + DLP gateway enforcement.

## 9. Approval

Approver: Michael Parrott (G0 for Phase 1). Approvals are recorded outside this file, bound to the commit SHA of this `spec.md`.
