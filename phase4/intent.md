# Intent: Phase 4 Production Hardening & Repository Completion

| | |
|---|---|
| Level | L1/L2 Production Hardening + Repository Completion |
| Target directory | `/workspace/meta-factory/phase0-golden-factory/phase4/`, `l2/infra/k8s/prod-ingress-networkpolicy.yaml`, `policy-sim/rego/network_dual.rego`, root `README.md`, `verify-all.sh`, `.github/workflows/ci.yml` |
| Baseline | Phase 3 committed locally on `main` at `38fac4b` (80/80 PASS across Phases 0–3, 14/14 strict Rego v1 modules) |
| Status | Approved by Michael ("Proceed to completing meta-factory-gb") |
| Date | December 25, 2026 |

## Problem

Phases 0–3 delivered the full 4-phase v1.0 Meta-Factory architecture (all 5 domain profiles, Copier lifecycle, tiered 5×3 evals, 4-ring canary rollout, drift scanner, upward feedback, fleet metrics, OPA cost controls, compliance evidence packs, and Backstage descriptors). Before publishing `CaylentDev/Meta-Factory-GB` as a complete, production-hardened reference repository, five hardening and completion gaps remain:
1. Standard YAML/path/review parsers can be bypassed by duplicate YAML keys, Unicode/case lookalike paths, unmapped acceptance criteria, or unknown review finding types.
2. Staging network isolation enforces only staging-side egress; a newly started staging pod can race staging egress rules unless production also enforces default-deny ingress rejecting staging namespaces.
3. Maintain bands lack business-calendar seasonality (holidays, weekends, month-end) and outlier-resistant historical baselines.
4. Model gateway DLP and atomic budget enforcement should be demonstrated over a real local `AF_UNIX` socket server, not only static policy checks.
5. The repository needs a polished root `README.md`, a single unified `./verify-all.sh` runner, and a SHA-pinned GitHub Actions CI workflow (`.github/workflows/ci.yml`).

## Proposed Outcome

Add all five hardening and repository-completion capabilities **additively**, keeping all 296 tracked Phase 0–3 source files byte-identical and all 80 prior tests green.
