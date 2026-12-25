# Intent: Phase 1 L2 Blueprint Generator and Policy Engine

| | |
|---|---|
| Level | L2 Meta-Factory (stamps out L1 child factories) |
| Target directory | `/workspace/meta-factory/phase0-golden-factory/phase1/` (artifacts); L2 code under `l2/` and policy under `policy-sim/` at repo root (proposed in `plan.md`) |
| Governing blueprint | `../Meta-Factory-Reference-Architecture-v1.0.md` (Sections 2, 4, 5, 7, 8) |
| Baseline | Phase 0 golden factory, pushed to `CaylentDev/Meta-Factory-GB` `main` at `42befe4`; `./verify.sh` 19/19 |
| Methodology | Anthropic AI-native SDLC at L2: Plan (`intent.md`) -> Design (`spec.md` + `spec.yaml`) -> Build (`plan.md`, diff) -> Test -> Deploy -> Maintain. L2 keeps the playbook's order: blueprint releases need human platform approval (Section 3.1) |
| Status | Plan-mode / G0 checkpoint. No Phase 1 code written. Awaiting Michael's approval |
| Date | December 24, 2026 |

## Problem

Phase 0 proved the L1 loop by **hand-building** one golden `batch-elt` child factory, `factory-claims-analytics`. Stamping more factories by hand does not scale, and nothing yet guarantees that a second factory gets the same guardrails: manifest validation, protected paths, policy-owned enforcement workflows, staging isolation from production data, model-gateway ZDR/DLP, and supply-chain evidence. v1.0 Section 7 defines Phase 1 as turning the golden factory into a stamped, versioned L2 product. The risk is breaking Phase 0 while generalizing it.

## Proposed outcome

An L2 generator that, given a valid `factory-manifest.yaml`, uses **Copier only** (`copier copy` on Day 1, `copier update` on Day 2 and later) to produce a child factory from a **shared blueprint core plus a profile overlay**. Phase 1 supports two profiles:

1. **`batch-elt`**: renders byte-for-byte equivalent to the Phase 0 golden factory (up to templated names), which becomes the first reference factory.
2. **`rag-agent`**: a new AI/ML workflow profile with a retrieval and generation pipeline, an eval harness (retrieval recall, answer faithfulness/groundedness, citation accuracy), PII/DLP checks on retrieved context and answers, and model/prompt version recording.

Around the generator:

- **Manifest validation:** JSON Schema plus real OPA/Rego: profile menu, `regulated` staging-data rule, classification ceiling, separation of duties, and missing policy owners.
- **Policy ownership:** `policy-sim/` grows into an L2 policy bundle that mirrors `meta-factory-policy`: OPA/Rego bundles, policy-enforcement reusable GitHub Actions workflows pinned by commit SHA, and GitHub Org Rulesets definitions covering every protected path.
- **Provisioning templates:** cloud-agnostic OpenTofu modules and Kubernetes `NetworkPolicy` manifests; staging agent pods and jobs have no network route to production data stores, checked statically by OPA.
- **Data-leak controls:** model gateway ZDR + DLP config policy for `confidential`/`regulated` factories; runner stdout/log redaction carried into both profiles.
- **Supply chain:** CycloneDX SBOM per generated factory, SHA-256 digests, and a signing / SLSA v1.2 provenance manifest scaffold.
- **Cross-harness audit:** `phase1/verify-phase1.sh` and `phase1/VERIFICATION.md`, with Phase 0 `./verify.sh` still passing 19/19 untouched.

## Affected users and systems

- **Michael Parrott / Breakthru Ventures:** approves this checkpoint at G0 and reviews the Phase 1 evidence.
- **Platform team (L2):** owns blueprint source, Copier templates, and module library.
- **Policy owners (Security/compliance):** own the policy bundle, enforcement workflows, and rulesets; approve enforcement changes.
- **Pilot L1 teams (simulated):** `claims-analytics` (`batch-elt`) and a new `policy-assistant` (`rag-agent`) team.
- **Second AI harness:** audits Phase 1 through `verify-phase1.sh` and `VERIFICATION.md`.

## Constraints

- **Phase 0 is frozen:** no edits to Phase 0 files (`factory-claims-analytics/`, `policy-sim/` existing files, `tests/`, `verify.sh`, `VERIFICATION.md`). Phase 1 adds files and may add new Rego modules beside the existing ones, but existing Rego rules and gate behavior stay unchanged.
- **Non-goals:** no Phase 2 reference-factory eval tiers (Fast/Full), rollout controller, canary rings, or fleet drift monitor; no streaming, feature-pipeline, or ML-training profiles; no real GitHub org, Kubernetes cluster, or cloud account; no real model calls.
- **Local tooling today:** `copier`, `tofu`, `kubectl`, `cosign`, and `docker` are not installed. `copier` is proposed as a `.venv` addition at Build start; the others stay static stand-ins (see `plan.md`).
- **Decisions:** D1-D4 stay at v1.0 defaults as approved for Phase 0. D5 (GitHub control plane), D6 (Kubernetes runtime), and D7 (Claude via ZDR + DLP gateway) are assumed.

## Exit criteria (v1.0 Section 7, Phase 1, plus cross-harness checks)

1. **Two child factories in different profiles** (`batch-elt`, `rag-agent`) generated with `copier copy`; each passes its handover smoke test ("hello pipeline" for `batch-elt`, a retrieval-and-answer smoke for `rag-agent`), with a policy report and SBOM attached to the provisioning record (Contract A).
2. The generated `batch-elt` factory is equivalent to the Phase 0 golden factory, and a Phase 0-style L1 run inside the generated factory still passes its gates.
3. **Non-compliant manifests rejected** by schema/OPA.
4. **Protected paths enforced** in both generated profiles, including `.copier-answers.yml` and `.factory-lock.yaml`.
5. **Staging pods have no route to production data** (static OPA check on `NetworkPolicy` / egress config).
6. `copier update` upgrades a pinned factory cleanly, preserves L1-owned files, and leaves locked and protected files consistent with the new blueprint.
7. `phase1/verify-phase1.sh` exits 0 with every positive and negative test passing; `./verify.sh` (Phase 0) still passes 19/19.

## Open questions

- Q1: Approve installing `copier` (and its dependency `jinja2`) into the project-local `.venv` at Build start? The plan uses Copier's Python API or CLI from `.venv/bin`.
- Q2: Where should the policy bundle live: expand `policy-sim/` in place (proposed), or create a sibling `meta-factory-policy/` directory that mirrors the separate policy repository?
- Q3: Should the `rag-agent` profile use a fully local deterministic retriever and generator (proposed, zero API cost), with the frontier model left behind the gateway interface?
- Q4: Should the `batch-elt` equivalence check require byte-identical files, or allow documented differences such as the `.factory-lock.yaml` digest?
