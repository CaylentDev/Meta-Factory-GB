# Plan: Phase 1 L2 Blueprint Generator and Policy Engine

Implements `phase1/spec.md` after Michael's G0 approval. Status: proposed. No Phase 1 implementation code written; `copier` not installed.

## 1. Current local state (checked December 24, 2026)

- Repo `/workspace/meta-factory/phase0-golden-factory`, `main` at `42befe4`, remote `origin` = `CaylentDev/Meta-Factory-GB` (nothing will be pushed).
- Present: `.venv` (pytest 9.2.0, PyYAML 6.0.5, jsonschema 4.26.0, duckdb 2.0.1), static `tools/bin/opa` 1.23.3, git, gh, jq, node, uv.
- Absent: `copier`, `tofu`/`terraform`, `kubectl`, `cosign`, `docker`, `make`.

**Proposed `.venv` addition at Build start:** `uv pip install --python .venv/bin/python copier` (pulls `jinja2` and related deps). Nothing global.

## 2. Real vs. simulated boundaries

| Component | Phase 1 status |
|---|---|
| OPA/Rego evaluation (`tools/bin/opa`) | real |
| JSON Schema validation | real |
| Copier `copy` / `update` | real (after installing `copier` into `.venv`) |
| Git history for upgrade PRs (local repos) | real |
| DuckDB for pipeline smoke tests | real |
| Phase 0 gate suite regression | real |
| OpenTofu apply / state | simulated: `.tf` templates rendered statically to JSON; no `tofu` |
| Kubernetes NetworkPolicy enforcement | simulated: manifests checked statically by OPA; no cluster |
| GitHub Org Rulesets / reusable workflows execution | simulated: definitions validated statically; no GitHub org |
| cosign signing / SLSA attestation | simulated: SHA-256 digests + SBOM + provenance JSON with `unsigned-local` |
| Model gateway ZDR/DLP | simulated: config policy checked by OPA; no live gateway |
| `rag-agent` model calls | simulated: deterministic local retriever/generator, zero API cost |

## 3. Proposed file tree (additions only; Phase 0 files unchanged)

```
phase0-golden-factory/
  l2/
    blueprint/                         # Copier template
      copier.yml                       # questions mapped from factory-manifest.yaml; _subdirectory: template
      template/
        {{ _copier_conf.answers_file }}.jinja   # -> .copier-answers.yml (Copier default)
        .factory-lock.yaml.jinja
        ...shared core (Section 4.3 layout)...
        pipelines/ ... profile-conditional files
    manifests/
      claims-analytics.batch-elt.yaml
      policy-assistant.rag-agent.yaml
      negative/*.yaml
    generator/stamp.py                 # validate manifest -> copier copy -> lock -> smoke -> policy report -> SBOM -> record
    generator/upgrade.py               # copier update dry-run + apply, preservation checks
    infra/modules/child-factory/*.tf
    infra/k8s/staging-networkpolicy.yaml
    infra/render.py                    # static HCL/manifest -> JSON for OPA
    gateway/model-gateway.yaml
    supplychain/{sbom.py,provenance.py}
  policy-sim/
    rego/manifest_phase1.rego          # new module: profile menu, modules menu, policy owners present, masking standard
    rego/network.rego                  # new: staging egress / NetworkPolicy
    rego/gateway.rego                  # new: ZDR + DLP
    rego/supplychain.rego              # new: SHA-pinned workflow refs, ruleset/CODEOWNERS/paths consistency
    bundle/                            # versioned policy bundle
    workflows/{enforce-gates,staging-deploy,human-release,policy-scan,signature-check}.yml
    rulesets/child-factory-protected-paths.ruleset.json
  phase1/
    intent.md  spec.md  plan.md
    contracts/generated_factory.contract.yaml
    evals/{generation,policy,network,gateway,upgrade,regression}/
    tests/run_phase1_suite.py
    verify-phase1.sh
    VERIFICATION.md
    reports/verify-phase1-report.json
```

If Copier's handling of profile-conditional files proves awkward, the fallback is a post-copy step in `stamp.py` that removes the other profile's files, recorded in `VERIFICATION.md`.

## 4. Implementation order

1. Record Phase 0 baseline: `git rev-parse HEAD`, SHA-256 of every Phase 0 tracked file, and run `./verify.sh` (expect 19/19).
2. Install `copier` into `.venv`; record version.
3. Extract the blueprint core and `batch-elt` overlay from `factory-claims-analytics/` into the Copier template; template only names that vary (factory name, owner, classification, risk tier, staging data, profile).
4. Add manifest Phase 1 Rego module and manifest validation CLI.
5. Build `stamp.py`: validate -> `copier copy` -> write lock -> generate fixtures -> smoke -> policy report -> SBOM -> provenance -> provisioning record.
6. Achieve `batch-elt` equivalence with the golden factory; document allowed differences.
7. Build the `rag-agent` overlay: local retriever/generator, eval harness, PII/DLP checks, version record, smoke test.
8. Build `upgrade.py`: blueprint 1.4.0 change, `copier update` dry-run and apply.
9. Add policy bundle, reusable workflows, rulesets, and consistency checks.
10. Add OpenTofu templates, NetworkPolicy manifests, static renderer, and `network.rego`.
11. Add gateway config and `gateway.rego`; carry log redaction into both profiles.
12. Write Phase 1 tests, `verify-phase1.sh`, `VERIFICATION.md`; re-run Phase 0 `./verify.sh`; confirm Phase 0 files unchanged against the baseline hashes.

## 5. Positive and negative test matrix

| ID | Type | Scenario | Expected |
|---|---|---|---|
| P1-1 | Positive | `copier copy` from `claims-analytics.batch-elt.yaml` | Generated factory equivalent to golden; hello-pipeline smoke passes; lock files pinned; policy report + SBOM + provisioning record present |
| P1-2 | Positive | `copier copy` from `policy-assistant.rag-agent.yaml` | Generated; retrieval-and-answer smoke passes; recall, faithfulness, citation evals meet thresholds; PII checks pass |
| P1-3 | Positive | `copier update` 1.3.0 -> 1.4.0 on a pinned factory with L1 edits; dry-run first | Dry-run writes nothing; L1-owned files preserved; protected files match 1.4.0; `contracts/`/`evals/` unchanged; lock updated |
| P1-4 | Positive | Isolated staging NetworkPolicy (default-deny egress + staging/gateway allow-list) | OPA passes |
| P1-5 | Positive | Gateway config with ZDR + DLP for `confidential` factory | OPA passes |
| P1-6 | Positive | Phase 0 `./verify.sh` and Phase 0 file hashes | 19/19; no Phase 0 file changed |
| P1-7 | Positive | Generated `batch-elt` factory runs the Phase 0 L1 gate chain (G0-G5) | Passes |
| N1-1 | Negative | `regulated` manifest with `staging_data: masked`, no exception | Rejected |
| N1-2 | Negative | Unknown profile (`quantum-etl`) and valid-but-unavailable profile (`streaming`) | Rejected |
| N1-3 | Negative | Missing or empty `policy_owners` | Rejected |
| N1-4 | Negative | Bot identity as approver; `elevated` with same code owner and release manager | Rejected |
| N1-5 | Negative | Module outside the profile's menu; schema-invalid manifest | Rejected |
| N1-6 | Negative | Builder edits protected paths in each generated profile (`.copier-answers.yml`, `.factory-lock.yaml`, `REVIEW.md`, `bands.yaml`, `.claude/agents/`, `devcontainer.json`, `.github/CODEOWNERS`, workflows, `platform/`) | Blocked in both profiles |
| N1-7 | Negative | Non-variable `infra/` diff in each generated profile; `REVIEW.local.md` weakening | Blocked |
| N1-8 | Negative | NetworkPolicy allowing egress to production namespace or CIDR; staging config without default-deny | Rejected |
| N1-9 | Negative | Gateway without ZDR, or without DLP, for `confidential`/`regulated` factory | Rejected |
| N1-10 | Negative | Enforcement workflow referenced by tag/branch instead of commit SHA | Rejected |
| N1-11 | Negative | Ruleset missing a protected path present in `paths.rego`/CODEOWNERS | Detected |
| N1-12 | Negative | `copier update` attempts to overwrite an L1-owned edit or locked file | Conflict reported, not silently applied |
| N1-13 | Negative | Spec in generated `rag-agent` factory exceeds manifest classification ceiling | Rejected |
| N1-14 | Negative | Copier or OPA missing | Fail closed |

Totals: 7 positive, 14 negative.

## 6. Report schema

`phase1/reports/verify-phase1-report.json` reuses `metafactory/phase0-verify-report/v1` shape with `"schema": "metafactory/phase1-verify-report/v1"`, plus `phase0_regression` (`passed`, `failed`) and `phase0_files_unchanged` (boolean). Validated with jsonschema.

## 7. Risks and mitigations

- **Template drift from golden factory:** equivalence test P1-1; allowed differences listed in `VERIFICATION.md`.
- **Copier update conflicts:** report, never auto-resolve (N1-12).
- **Phase 0 regression:** baseline hashes plus P1-6.
- **Scope creep into Phase 2:** no eval tiers, rings, or rollout controller.

## 8. Stop point

Build starts only after Michael approves `phase1/intent.md`, `phase1/spec.md`, and this `plan.md`.
