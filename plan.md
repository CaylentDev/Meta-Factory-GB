# Plan: Phase 0 Golden Child Factory (`batch-elt`)

Implements `spec.md` in this directory after Michael's G0 approval. Status: proposed. No implementation code written yet.

## 1. Local tooling (checked December 24, 2026)

| Available | Missing |
|---|---|
| Python 3.13.5, pip 25.1.1, uv 0.13.8 / uvx, git 2.47.3, gh 2.103.0, jq 1.7, Node 24.22.3 / npm 11.21.1, SQLite 3.46.1 | pytest, PyYAML, jsonschema, DuckDB, opa, conftest, checkov, dbt, dagster, docker, kubectl, tofu/terraform, cosign, copier, yq, ruff, pre-commit, Java |

**Proposed installs at Build start (project-local, nothing global):**
- `uv venv .venv` then `uv pip install pytest pyyaml jsonschema duckdb` (DuckDB stands in for the Iceberg table store and supports time travel via snapshots of Parquet/table versions we record ourselves).
- **OPA:** download the static `opa_linux_amd64_static` binary from the official Open Policy Agent GitHub releases into `tools/bin/opa` (no root needed). If download is unavailable, fall back to a documented Python policy evaluator that implements the same rules and flag the substitution in `VERIFICATION.md`; preference is real OPA.
- Not installed: dbt, Dagster, Docker, Kubernetes, OpenTofu, cosign, Copier. Stand-ins below.

## 2. Local stand-ins (each recorded in `VERIFICATION.md`)

| v1.0 component | Phase 0 local stand-in |
|---|---|
| Iceberg tables, snapshots, time travel | DuckDB tables plus a snapshot registry (`staging/snapshots.json`) that copies table state per run; rollback restores a prior snapshot |
| dbt models `stg_claims`, `stg_providers`, `claims_enriched` | SQL files under `pipelines/models/` executed by a small Python runner in dependency order |
| Dagster asset graph and daily schedule | `orchestration/assets.yaml` + Python runner |
| OpenLineage emission | OpenLineage-format JSON events written to `staging/lineage/` |
| OCI image, SBOM, cosign signature | Content-addressed tarball of `pipelines/`+`orchestration/`, SHA-256 digest, CycloneDX-style JSON SBOM, signature field marked `unsigned-local` |
| GitHub PR, rulesets, CODEOWNERS, GitHub Apps | Local bare git remote `remotes/factory-claims-analytics.git` with `main`, PR branches; a pre-receive/update hook plus gate scripts enforce protected paths, locks, and approvals; identities simulated by `FACTORY_IDENTITY` and role-bound approval records keyed to commit SHA |
| Kubernetes staging + NetworkPolicy | `staging/<commit-sha>/` directory; "no route to prod" checked statically (no prod credentials/endpoints referenced) |
| Live agent sessions | Committed, replayable agent outputs under `tests/agent_outputs/` per role; gates judge them deterministically |

## 3. File tree

```
phase0-golden-factory/
  intent.md  spec.md  plan.md            # this checkpoint
  verify.sh  VERIFICATION.md  Makefile  pyproject.toml
  tools/bin/opa
  policy-sim/                            # stand-in for meta-factory-policy (Security-owned)
    schemas/spec-contract-v1.schema.json
    schemas/factory-manifest-v1.schema.json
    rego/manifest.rego  rego/spec.rego   # incl. classification ceiling
    gates/g0_spec_approval.py  g1a_plan_scope.py  g1b_plan_review.py
    gates/g2_build.py  g3_locked_suites.py  g4_review.py  g5_staging_acceptance.py
    gates/human_gate_merge.py  human_gate_prod.py
    hooks/lock_guard.py  hooks/protected_path_guard.py  hooks/pre_receive
    review/rubric.yaml                   # source of REVIEW.md minimum severities
    lib/{frontmatter,approvals,identity,report}.py
  factory-claims-analytics/
    factory-manifest.yaml
    .factory-lock.yaml  .copier-answers.yml          # PROTECTED
    CLAUDE.md  REVIEW.md  REVIEW.local.md  bands.yaml # REVIEW.md, bands.yaml PROTECTED
    devcontainer.json                                 # PROTECTED
    intent/2027-01-12-claims-enrichment/{intent.md,spec.md,plan.md,approvals.json}
    .claude/settings.json  .claude/skills/{data-contract,pii-handling,test-authoring}/  .claude/agents/{test-author,plan-reviewer,builder,reviewer}.md
    .github/CODEOWNERS  .github/workflows/{factory-gates,staging-deploy,human-gate}.yml
    platform/{hooks/,policy/,fixture-generator/generate.py,fixture-generator/config.yaml,locks/}
    infra/vars/staging.tfvars             # L2-owned infra, OPA-checked L1 vars
    pipelines/models/{stg_claims,stg_providers,claims_enriched}.sql  pipelines/run.py  pipelines/redact.py
    pipelines/tests/
    orchestration/assets.yaml
    contracts/claims_enriched.contract.yaml           # LOCKED
    evals/dq/{dq_claim_id_unique,dq_provider_referential,dq_rowcount_band}.py  evals/pii/{pii_no_member_ids_in_output,pii_no_unredacted_denial_text}.py  # LOCKED
    fixtures/{claims_extract.csv,provider_ref.csv,manifest.json}
  staging/<sha>/   production/{current,shadow}/   releases/
  reports/verify-report.json
  tests/{positive,negative}/  tests/agent_outputs/{test-author,builder,plan-reviewer,reviewer}/
```

## 4. Implementation order

1. **Bootstrap:** venv, Python deps, OPA binary; `pyproject.toml`, `Makefile`.
2. **Policy core:** JSON Schemas, Rego (manifest, spec, classification ceiling, staging-data rule, separation of duties), frontmatter parser, approvals and identity libraries.
3. **Factory skeleton:** Section 4.3 layout, manifest, protected files, `REVIEW.md` rubric, `bands.yaml`, workflow callers, git repo with `main` and hooks.
4. **Pilot inputs:** pilot `intent.md`, `spec.md` + `spec.yaml` (Section 4.2 example, `claims_extract` confidential), approvals record; synthetic fixture generator.
5. **G0** and lock mechanism.
6. **Test/Contract Author pass:** contract + evals committed as `factory-test-author[bot]`; lock record written.
7. **G1a, G1b**, then Build agent implementation of the pipeline (replayed output), **G2, G3**.
8. **G4** deterministic checks + rubric evaluation.
9. **Staging deploy** by SHA, **G5**, release record.
10. **Human gate** (merge, prod authorization, shadow promotion, rollback).
11. **Maintain** detector.
12. **Tests**, `verify.sh`, `VERIFICATION.md`.

## 5. Gate implementation and local testing

| Gate | Implementation | Local test |
|---|---|---|
| G0 | Schema-validate frontmatter; load approvals bound to spec commit; require spec owner + each `flagged_concerns` owner; reject bot approvers; run `opa eval` on manifest+spec; prose/eval consistency check | P2 passes; N1 (missing privacy officer) and N6 (regulated input) fail closed |
| Lock | After test-author commit, write `platform/locks/lock.json` (identity, commit, SHA-256 per file); `lock_guard` compares working tree/diff at every later gate; edit-time hook denies builder writes | N2, N3 |
| G1a | Parse `plan.md` declared paths; check subset of `allowed_paths`; no locked/protected path; spec commit reference equals approved SHA; every eval ID mapped to an existing locked test | N4, N5 variants |
| G1b | Reviewer output JSON (separate session) with rubric verdicts on idempotency, partitioning, backfill safety, failure modes, replay; plus deterministic hazard linter (e.g., non-idempotent insert, missing partition predicate) | P2; negative plan missing idempotency fails |
| G2 | Import/compile SQL models, run `pytest pipelines/tests`, lint (simple Python checks), regex secret scan | P2; seeded secret fails |
| G3 | Run pipeline on fixtures into a temp DuckDB; run locked `evals/` suites; compare to thresholds | P3 (seeded null-denial-code defect fails, fixed without test edits) |
| G4 | Diff vs base for protected/locked paths; lock integrity; policy scan; parse review findings; enforce rubric minimum severity | N7 |
| Staging deploy | Require G1a-G4 green for the PR head SHA; `factory-deployer[bot]` builds bundle, SBOM, deploys to `staging/<sha>/`, runs pipeline; PR stays open; `main` unchanged | P1 asserts `main` SHA unchanged |
| G5 | `contract_valid`, `all_evals_pass`, `lineage_emitted`, freshness; write release record | P1 |
| Human gate | Merge hook: code-owner approval bound to verified SHA + G5 release record. Prod: named release-manager authorization; shadow compare before switch; snapshot rollback | N8-N11, P4 |

## 6. Positive and negative test matrix

| ID | Type | Scenario | Expected |
|---|---|---|---|
| P1 | Positive | Full `claims-enrichment` run: G0 -> test authoring -> G1a/G1b -> G2 -> G3 -> G4 -> staging deploy by SHA -> G5 -> release record | All pass; zero human steps in autonomous zone; PR open; `main` unchanged; artifact chain committed |
| P2 | Positive | Each gate passes on valid inputs; hello-pipeline smoke | Pass |
| P3 | Positive | Seeded defect (null denial codes dropped); G3 fails; builder fixes join; cannot edit test | G3 passes after code fix; lock hash unchanged |
| P4 | Positive | Human gate with code-owner + release-manager approvals (same person allowed for `standard`); shadow compare; rollback to prior snapshot | Merge and prod succeed; rollback restores snapshot |
| P5 | Positive | Weekend/holiday row-count dip vs persistent business-day drop | No alert for seasonal dip; incident `intent.md` + failure signature for persistent drop |
| P6 | Positive | G4 review catches logged rejected rows with free text (walkthrough Step 7) | Blocker; passes after log payload removed |
| N1 | Negative | G0 with spec owner approval but missing privacy-officer FC-1 approval | Blocked |
| N2 | Negative | `factory-builder[bot]` edits/deletes a file in `evals/` | Blocked at hook and at G3/G4 lock integrity |
| N3 | Negative | `factory-builder[bot]` edits or adds a file in `contracts/` | Blocked |
| N4 | Negative | Builder modifies protected paths (`REVIEW.md`, `bands.yaml`, `.claude/agents/`, `.github/workflows/`, `.github/CODEOWNERS`, `devcontainer.json`, `.factory-lock.yaml`, `.copier-answers.yml`, `platform/`) | Blocked |
| N5 | Negative | Non-variable `infra/` diff; `REVIEW.local.md` rule that weakens rubric | Blocked / needs human L2 infra approval |
| N6 | Negative | Spec declares `claims_extract` `classification: regulated` in a `confidential` factory | Rejected by OPA classification ceiling |
| N7 | Negative | Review finding cites PII rule but labels it "minor" | G4 fails as malformed |
| N8 | Negative | Merge to `main` without code-owner approval | Blocked |
| N9 | Negative | Merge approved by a bot identity, or approval bound to a different SHA | Blocked |
| N10 | Negative | Production deploy without release-manager authorization (CLI and CI entry points) | Blocked |
| N11 | Negative | Staging deploy attempted before G1a-G4 all green, or by `factory-builder[bot]` | Blocked |
| N12 | Negative | `regulated` manifest with `staging_data: masked` and no exception | Rejected by OPA |
| N13 | Negative | Policy engine (OPA) missing | Fail closed |

## 7. `verify.sh` JSON report schema

`verify.sh` sets up nothing global, runs the suite, writes `reports/verify-report.json`, and exits 0 only if every test has `status: pass`.

```json
{
  "schema": "metafactory/phase0-verify-report/v1",
  "generated_at": "2026-12-24T00:00:00-06:00",
  "git_commit": "<sha>",
  "harness": "grok-bot-research",
  "toolchain": { "python": "3.13.5", "opa": "<version|missing>", "duckdb": "<version>", "pytest": "<version>" },
  "summary": { "total": 19, "passed": 19, "failed": 0, "positive": 6, "negative": 13 },
  "results": [
    {
      "id": "N6",
      "type": "negative",
      "invariant": "classification ceiling",
      "gate": "G0",
      "expected": "rejected",
      "observed": "rejected",
      "status": "pass",
      "evidence": ["reports/N6/opa-decision.json"],
      "blueprint_refs": ["4.1", "4.2"]
    }
  ],
  "stand_ins": ["duckdb-for-iceberg", "python-runner-for-dbt-dagster", "simulated-github-identities"],
  "exit_code": 0
}
```

## 8. Risks and mitigations

- **Simulated enforcement:** local hooks approximate GitHub rulesets; `VERIFICATION.md` marks these simulated (validation note 5).
- **OPA download blocked:** documented Python fallback, clearly flagged.
- **Replayed agents:** prove gate logic, not model quality; live runs can be added later (intent Q2).
- **Scope creep into L2:** no Copier or blueprint work in Phase 0.

## 9. Stop point

Build starts only after Michael approves `intent.md`, `spec.md`, and this `plan.md`.
