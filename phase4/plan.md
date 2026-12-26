# Plan: Phase 4 Production Hardening & Repository Completion

## Implementation Order
1. Record Phase 0–3 baseline SHA-256 hashes (`phase4/baseline-phase0-3-hashes.json`, 296 files).
2. Add `l2/infra/k8s/prod-ingress-networkpolicy.yaml` and `policy-sim/rego/network_dual.rego` (verify 15/15 strict Rego v1).
3. Implement `phase4/hardening/` (`strict_yaml.py`, `path_guard_hardened.py`, `ast_ac_checker.py`, `review_grader_hardened.py`).
4. Implement `phase4/maintain/` (`business_calendar.yaml`, `maintain_calendar.py`).
5. Implement `phase4/gateway/gateway_server.py` (live `AF_UNIX` HTTP/JSON proxy).
6. Implement `phase4/tests/run_phase4_suite.py`, `phase4/verify-phase4.sh`, `policy-sim/schemas/verify-phase4-report-v1.schema.json`, and `phase4/VERIFICATION.md`.
7. Add root `README.md`, `./verify-all.sh`, and `.github/workflows/ci.yml`.
8. Run `./verify-all.sh` end-to-end and commit cleanly on local `main` (do not push).

## Phase 4 Test Matrix (8 positive + 10 negative = 18 tests)
- **Positive (P4-1..P4-8):** clean strict YAML, clean hardened path guard, valid AST AC mapping, complete fail-closed review, valid dual-sided network policies, calendar holiday quiet + outlier resistance, live `AF_UNIX` gateway clean request + atomic ledger settle/refund, Phase 0–3 baseline 296 files byte-identical.
- **Negative (N4-1..N4-10):** duplicate YAML key (top & nested), NFKC/control-char/null-byte/`.git`/traversal attacks, missing `test_acNN` in AST, unknown review finding forced to `blocker`, review missing changed file in `files_reviewed`, missing/permissive prod-side ingress NetworkPolicy rejected by `network_dual.rego`, Tuesday dip breaches + future-date leakage rejected, live `AF_UNIX` gateway blocks PII payload + external URL payload, live `AF_UNIX` gateway blocks over-budget & concurrent-overspend requests, missing OPA fails closed.
