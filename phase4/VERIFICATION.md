# Phase 4 Verification Guide (Production Hardening & Repository Completion)

## Quick Run
```bash
./phase4/verify-phase4.sh
# Or run all phases + pytest in one command:
./verify-all.sh
```

## Invariants Verified (8 Positive + 10 Negative = 18 Tests)

| Component | Files | Tests | Status |
|---|---|---|---|
| Strict YAML duplicate-key rejection | `phase4/hardening/strict_yaml.py` | P4-1, N4-1 | real |
| NFKC/case-folded/control-char/`.git` path guard | `phase4/hardening/path_guard_hardened.py` | P4-2, N4-2 | real |
| Python `ast` AC-NN -> `test_acNN` mapper | `phase4/hardening/ast_ac_checker.py` | P4-3, N4-3 | real (zero execution) |
| Fail-closed review grader (unknown -> blocker, full coverage) | `phase4/hardening/review_grader_hardened.py` | P4-4, N4-4, N4-5 | real |
| Dual-sided staging/prod NetworkPolicy isolation | `l2/infra/k8s/prod-ingress-networkpolicy.yaml`, `policy-sim/rego/network_dual.rego` | P4-5, N4-6 | real OPA v1.23.3 (15/15 strict Rego) |
| Calendar-aware median/MAD maintain bands | `phase4/maintain/business_calendar.yaml`, `maintain_calendar.py` | P4-6, N4-7 | real deterministic calendar + anti-leakage |
| Live `AF_UNIX` DLP + atomic budget model gateway | `phase4/gateway/gateway_server.py` | P4-7, N4-8, N4-9 | real `AF_UNIX` HTTP/JSON server (upstream simulated) |
| Fail-closed OPA + 296-file Phase 0–3 baseline integrity | `phase4/baseline-phase0-3-hashes.json` | P4-8, N4-10 | real SHA-256 verification |
