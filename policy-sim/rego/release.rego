package metafactory.release

import rego.v1

# Input shape:
# {
#   "candidate_digest": "sha256:...",
#   "fast_tier": { "passed": true, "candidate_digest": "..." },
#   "full_tier": {
#     "passed": true,
#     "candidate_digest": "...",
#     "profiles_skipped": 0,
#     "projected_model_spend_usd": 12.0,
#     "projected_ci_minutes": 30,
#     "budget_cap": { "max_model_spend_usd": 50.0, "max_ci_minutes": 90 },
#     "policy_owner_budget_override": false
#   },
#   "platform_human_approved": true
# }

# REL-001: Fast tier must pass on the same candidate digest
deny contains msg if {
	not input.fast_tier.passed
	msg := "REL-001: Fast-tier eval did not pass"
}

deny contains msg if {
	input.fast_tier.candidate_digest != input.candidate_digest
	msg := "REL-002: Fast-tier digest does not match release candidate digest"
}

# REL-003: Full tier must pass on the same candidate digest
deny contains msg if {
	not input.full_tier.passed
	msg := "REL-003: Full-tier eval did not pass on release candidate"
}

deny contains msg if {
	input.full_tier.candidate_digest != input.candidate_digest
	msg := "REL-004: Full-tier digest does not match release candidate digest"
}

# REL-005: Profiles may never be silently skipped
deny contains msg if {
	input.full_tier.profiles_skipped > 0
	msg := sprintf("REL-005: Full-tier skipped %d profiles (skipping is forbidden)", [input.full_tier.profiles_skipped])
}

# REL-006: Budget cap enforcement (model spend + CI minutes) unless policy-owner override recorded
deny contains msg if {
	input.full_tier.projected_model_spend_usd > input.full_tier.budget_cap.max_model_spend_usd
	not input.full_tier.policy_owner_budget_override
	msg := sprintf("REL-006: Full-tier model spend $%.2f exceeds policy cap $%.2f without policy-owner override", [input.full_tier.projected_model_spend_usd, input.full_tier.budget_cap.max_model_spend_usd])
}

deny contains msg if {
	input.full_tier.projected_ci_minutes > input.full_tier.budget_cap.max_ci_minutes
	not input.full_tier.policy_owner_budget_override
	msg := sprintf("REL-007: Full-tier CI minutes %v exceeds policy cap %v without policy-owner override", [input.full_tier.projected_ci_minutes, input.full_tier.budget_cap.max_ci_minutes])
}

# REL-008: Human platform approval required for L2 release
deny contains msg if {
	not input.platform_human_approved
	msg := "REL-008: human platform approval required for L2 blueprint release"
}

allow if {
	count(deny) == 0
}
