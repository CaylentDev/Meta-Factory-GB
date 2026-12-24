package metafactory.paths

import rego.v1

protected_exact := {
	".factory-lock.yaml",
	".copier-answers.yml",
	"REVIEW.md",
	"bands.yaml",
	".claude/settings.json",
	".github/CODEOWNERS",
	"devcontainer.json",
}

protected_prefixes := [
	".claude/skills/",
	".claude/agents/",
	".github/workflows/",
	"platform/",
]

locked_prefixes := [
	"contracts/",
	"evals/",
]

is_protected(path) if {
	path in protected_exact
}

is_protected(path) if {
	some pref in protected_prefixes
	startswith(path, pref)
}

is_infra_non_var(path) if {
	startswith(path, "infra/")
	not startswith(path, "infra/vars/")
}

is_locked(path) if {
	some pref in locked_prefixes
	startswith(path, pref)
}

# Section 4.3 & 5.2: Non-L2 identities cannot modify protected paths
deny contains msg if {
	input.actor != "l2-upgrade[bot]"
	some p in input.changed_paths
	is_protected(p)
	msg := sprintf("PATH-001: actor '%s' is forbidden from modifying protected path '%s'", [input.actor, p])
}

# Section 4.3 & 5.2: infra/ is L2-owned; non-vars infra/ diffs require human L2 infra owner approval
deny contains msg if {
	not input.l2_infra_human_approved
	some p in input.changed_paths
	is_infra_non_var(p)
	msg := sprintf("PATH-002: non-variable infra/ change '%s' requires human L2 infrastructure owner approval", [p])
}

# Section 3.3 & 5.2: contracts/ and evals/ are locked read-only for Build/Fix
deny contains msg if {
	input.lock_active == true
	input.actor != "factory-test-author[bot]"
	some p in input.changed_paths
	is_locked(p)
	msg := sprintf("PATH-003: actor '%s' is blocked from modifying locked path '%s' while lock is active", [input.actor, p])
}

# Section 4.3: REVIEW.local.md may only tighten rules, never weaken REVIEW.md minimum severities
severity_rank := {
	"info": 0,
	"minor": 1,
	"important": 2,
	"blocker": 3,
}

deny contains msg if {
	some rule_id, local_sev in input.review_local_overrides
	base_sev := input.review_base_min_severity[rule_id]
	severity_rank[local_sev] < severity_rank[base_sev]
	msg := sprintf("PATH-004: REVIEW.local.md weakens rule '%s' from '%s' to '%s'", [rule_id, base_sev, local_sev])
}

allow if {
	count(deny) == 0
}
