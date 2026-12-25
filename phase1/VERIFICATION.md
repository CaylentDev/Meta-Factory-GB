# Phase 1 Cross-Harness Verification Map (`phase1/VERIFICATION.md`)

| | |
|---|---|
| Governing Blueprint | `/workspace/meta-factory/Meta-Factory-Reference-Architecture-v1.0.md` (Sections 2, 4, 5, 7, 8) |
| Harness | `grok-bot-research` |
| Verification Entrypoint | `./phase1/verify-phase1.sh` (emits `reports/verify-phase1-report.json`, schema `metafactory/phase1-verify-report/v1`) |
| Policy Engine | Real static Linux amd64 `./tools/bin/opa` (OPA v1.23.3, Rego v1, `opa check --strict`) |
| Scaffolder | Real Copier (`.venv/bin/copier`, v9.19.2) for both `copier copy` (Day 1) and `copier update` (Day 2+) |
| Phase 0 Baseline | Frozen at commit `42befe4` (82 tracked source files verified byte-identical; `./verify.sh` 19/19 PASS) |

## 1. Real vs. Simulated Boundary

| Component | Status | Implementation in Phase 1 |
|---|---|---|
| OPA / Rego policy evaluation (8 modules) | **real** | `./tools/bin/opa` (v1.23.3) running `policy-sim/rego/*.rego` (fail-closed) |
| JSON Schema validation | **real** | `jsonschema` validating `factory-manifest-v1`, `spec-contract-v1`, and `verify-phase1-report-v1` |
| Copier scaffolding & Day-2 upgrades | **real** | `.venv/bin/copier` (v9.19.2) executing `copier copy` and `copier update --pretend` / apply against git-tagged blueprint `v1.3.0` -> `v1.4.0` |
| Local git upgrade history & conflict detection | **real** | Isolated local git repos; inline conflict markers detected without silent overwrite |
| DuckDB pipeline & RAG eval smoke tests | **real** | DuckDB v2.0.1 (`batch-elt`) and deterministic Python eval harness (`rag-agent`) |
| Phase 0 regression & file-hash immutability | **real** | Executes `./verify.sh` (19/19) + verifies all 82 baseline hashes in `phase1/baseline-phase0-hashes.json` |
| OpenTofu provisioning (`tofu apply`) | **simulated** | Cloud-agnostic `.tf` modules in `l2/infra/modules/child-factory/`; rendered statically by `l2/infra/render.py` (no `tofu` CLI) |
| Kubernetes `NetworkPolicy` enforcement | **simulated** | Real K8s YAML in `l2/infra/k8s/staging-networkpolicy.yaml` validated statically by OPA `network.rego` (no cluster) |
| GitHub Org Rulesets & reusable workflows | **simulated** | Definitions in `policy-sim/rulesets/` and `policy-sim/workflows/` checked statically by OPA `supplychain.rego` (no GitHub org) |
| Sigstore cosign signing & SLSA attestation | **simulated** | Real CycloneDX 1.6 SBOM + SHA-256 digests + SLSA v1.2 provenance JSON (`l2/supplychain/`), marked `unsigned-local` |
| Model gateway ZDR / DLP enforcement | **simulated** | `l2/gateway/model-gateway.yaml` checked by OPA `gateway.rego` (no live gateway) |
| `rag-agent` LLM calls | **simulated** | Deterministic local retriever + grounded answer generator with citations and PII/DLP scrubbing (zero API cost) |

## 2. Architectural Invariant Traceability Matrix

| Invariant (v1.0 Ref) | Implementation Files | OPA Rules / Tools | Proven By |
|---|---|---|---|
| **Day-1 `batch-elt` stamping & golden equivalence** (2.3, 4.3, 7) | `l2/blueprint/`, `l2/generator/stamp.py`, `l2/manifests/claims-analytics.batch-elt.yaml` | Real `copier copy`, DuckDB smoke, CycloneDX SBOM, SLSA provenance | **P1-1**, **P1-7** |
| **Day-1 `rag-agent` stamping, evals & PII/DLP** (4.3, 4.5, 7) | `l2/blueprint/template/pipelines/*rag*/`, `l2/blueprint/template/evals/*rag*/`, `l2/manifests/policy-assistant.rag-agent.yaml` | Real `copier copy`, recall/faithfulness/citation/PII evals, `model_version.json` | **P1-2** |
| **Day-2 `copier update` (dry-run, L1 preservation, conflict reporting)** (2.1, 4.3, 5.1) | `l2/generator/upgrade.py` | Real `copier update --pretend` & apply (`v1.3.0` -> `v1.4.0`) | **P1-3**, **N1-12** |
| **Manifest policy: profiles, modules, `regulated`+`masked`, policy owners, SoD** (4.1, 5.2) | `policy-sim/rego/manifest.rego`, `policy-sim/rego/manifest_phase1.rego` | `MANIFEST-001..003`, `P1-MANIFEST-001..004` | **N1-1..N1-5** |
| **Protected paths & L2 `infra/` across both profiles** (4.3, 5.2) | `policy-sim/rego/paths.rego`, `policy-sim/hooks/protected_path_guard.py` | `PATH-001..004` | **N1-6**, **N1-7** |
| **Classification ceiling in `rag-agent` profile** (4.1, 4.2) | `policy-sim/rego/spec.rego`, `policy-sim/gates/g0_spec_approval.py` | `SPEC-001` | **N1-13** |
| **Staging network isolation (no route to prod)** (5.2) | `l2/infra/k8s/staging-networkpolicy.yaml`, `l2/infra/render.py`, `policy-sim/rego/network.rego` | `NET-001..004` | **P1-4**, **N1-8** |
| **Model gateway ZDR + DLP scrubbing** (5.2) | `l2/gateway/model-gateway.yaml`, `policy-sim/rego/gateway.rego` | `GW-001..003` | **P1-5**, **N1-9** |
| **Commit-SHA workflow pinning & Ruleset/CODEOWNERS/Rego parity** (2.4, 5.2, 5.3) | `policy-sim/workflows/*.yml`, `policy-sim/rulesets/*.json`, `policy-sim/rego/supplychain.rego` | `SC-001..003` | **N1-10**, **N1-11** |
| **Fail-closed on missing Copier or OPA** (5.2) | `l2/generator/stamp.py`, `policy-sim/lib/opa_client.py` | `CopierUnavailableError`, `OpaUnavailableError` | **N1-14** |
| **Phase 0 immutability & 19/19 regression** (7) | `phase1/baseline-phase0-hashes.json`, `./verify.sh` | 82-file SHA-256 check + Phase 0 suite | **P1-6** |

## 3. Documented Equivalence Differences (`batch-elt` vs. Phase 0 Golden)

Only 4 expected template-metadata files differ between the stamped `batch-elt` factory and the hand-built Phase 0 golden factory:
1. `.factory-lock.yaml`: records the real SHA-256 digest of `l2/blueprint/` instead of `phase0-golden-handbuilt`.
2. `.copier-answers.yml`: written natively by Copier with `_commit: v1.3.0` and template source path.
3. `CLAUDE.md`: generalized wording ("unredacted free-text PII").
4. `infra/vars/staging.tfvars`: includes templated `factory_name` and `domain_profile` variables.

All other files—including `bands.yaml`, `REVIEW.md`, `CODEOWNERS`, workflows, SQL models, runner, redactor, contracts, and all 5 locked evals—are **byte-for-byte identical**.
