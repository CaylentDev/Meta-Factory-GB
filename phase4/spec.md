---
spec_contract:
  schema: metafactory/spec-contract/v1
  risk_tier: standard
  allowed_paths:
    - phase4/
    - l2/infra/k8s/prod-ingress-networkpolicy.yaml
    - policy-sim/rego/network_dual.rego
    - policy-sim/schemas/verify-phase4-report-v1.schema.json
    - README.md
    - verify-all.sh
    - .github/workflows/ci.yml
  locked_paths: [phase4/evals/, phase4/contracts/]
  datasets:
    inputs:
      - { name: spec_and_review_documents, classification: internal }
      - { name: k8s_network_policies, classification: internal }
      - { name: maintain_metric_series, classification: internal }
    outputs:
      - { name: phase4_verification_report, format: json, partition_by: [phase], classification: internal }
      - { name: unified_verification_report, format: json, partition_by: [run], classification: internal }
  contracts:
    - phase4/contracts/verify_all.contract.yaml
  evals:
    - { id: strict_yaml_rejects_duplicates, path: phase4/tests/, threshold: "escapes == 0" }
    - { id: hardened_path_guard, path: phase4/tests/, threshold: "escapes == 0" }
    - { id: ast_ac_mapper, path: phase4/tests/, threshold: "unmapped_accepted == 0" }
    - { id: fail_closed_review_grader, path: phase4/tests/, threshold: "weak_accepted == 0" }
    - { id: dual_sided_network_isolation, path: phase4/tests/, threshold: "unilateral_accepted == 0" }
    - { id: calendar_maintain_bands, path: phase4/tests/, threshold: "false_alarms == 0 and missed_breaches == 0" }
    - { id: unix_socket_dlp_budget_gateway, path: phase4/tests/, threshold: "leaks == 0 and overspend == 0" }
    - { id: prior_phases_regression, path: phase4/tests/, threshold: "80/80 and 296 baseline files unchanged" }
  slos:
    freshness: "n/a (build-time)"
    staging_acceptance: [contract_valid, all_evals_pass, lineage_emitted]
  flagged_concerns:
    - { id: FC-P4-1, owner: security-policy-owner, resolution: "All Phase 4 additions are additive; zero Phase 0-3 tracked source files are modified" }
    - { id: FC-P4-2, owner: security-policy-owner, resolution: "Dual-sided network policy requires both staging egress and production ingress denial; CI pins actions by 40-char SHA and verifies OPA binary SHA-256" }
phase4:
  baseline_commit: "38fac4b"
  rego_module_count: 15
---
# Spec: Phase 4 Production Hardening & Repository Completion

## Functional Requirements

- **FR-1 Strict YAML Loader (`phase4/hardening/strict_yaml.py`):** Reject duplicate mapping keys at any nesting depth.
- **FR-2 Hardened Path Guard (`phase4/hardening/path_guard_hardened.py`):** Normalize Unicode via NFKC + `.casefold()`, reject control/invisible chars, null bytes, traversal (`..`), and `.git` segments (including mixed-case/Unicode lookalikes).
- **FR-3 AST Acceptance-Criterion Checker (`phase4/hardening/ast_ac_checker.py`):** Parse test files via Python `ast` (no code execution) and verify every spec criterion (`AC-01`, ...) maps to a real `test_acNN*` function.
- **FR-4 Fail-Closed Review Grader (`phase4/hardening/review_grader_hardened.py`):** Force any unknown finding type to `blocker` and reject reviews omitting any changed file from `files_reviewed`.
- **FR-5 Dual-Sided Network Isolation (`l2/infra/k8s/prod-ingress-networkpolicy.yaml` + `policy-sim/rego/network_dual.rego`):** Require BOTH staging egress denial AND production-namespace default-deny ingress rejecting staging namespaces.
- **FR-6 Calendar-Aware Maintain Bands (`phase4/maintain/business_calendar.yaml` + `maintain_calendar.py`):** Model US federal holidays, weekends, and month-end seasonality with median/MAD outlier-resistant baselines strictly from prior dates (zero future leakage).
- **FR-7 Real Local UNIX-Socket DLP + Atomic Budget Gateway (`phase4/gateway/gateway_server.py`):** Live `AF_UNIX` HTTP/JSON proxy with thread-safe atomic `Ledger.hold()/settle()/refund()`, inline-only payload enforcement, and PII DLP scrubbing.
- **FR-8 Repository Completion:** Root `README.md`, `./verify-all.sh` emitting `reports/verify-all-report.json`, and SHA-pinned `.github/workflows/ci.yml`.
