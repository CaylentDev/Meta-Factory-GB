package metafactory.supplychain

import rego.v1

# Input shape:
# {
#   "workflow_refs": [ { "file": "...", "uses": "org/repo/.github/workflows/x.yml@<40-hex-sha>" } ],
#   "ruleset_protected_paths": [...],
#   "codeowners_protected_paths": [...],
#   "rego_protected_paths": [...]
# }

# SC-001: Every reusable enforcement workflow caller must pin by 40-char hex commit SHA (never tag/branch)
deny contains msg if {
	some wf in input.workflow_refs
	not regex.match("@[0-9a-f]{40}$", wf.uses)
	msg := sprintf("SC-001: workflow '%s' reference '%s' is not pinned to a 40-char commit SHA", [wf.file, wf.uses])
}

# SC-002: Every Rego-protected path must be present in Org Rulesets
deny contains msg if {
	some p in input.rego_protected_paths
	not p in input.ruleset_protected_paths
	msg := sprintf("SC-002: Org Ruleset missing protected path '%s' required by paths.rego", [p])
}

# SC-003: Every Rego-protected path must be covered in CODEOWNERS
deny contains msg if {
	some p in input.rego_protected_paths
	not covered_by_codeowners(p)
	msg := sprintf("SC-003: CODEOWNERS missing protected path '%s' required by paths.rego", [p])
}

covered_by_codeowners(p) if {
	p in input.codeowners_protected_paths
}

covered_by_codeowners(p) if {
	some co in input.codeowners_protected_paths
	endswith(co, "/")
	startswith(p, co)
}

allow if {
	count(deny) == 0
}
