package metafactory.approvals

import rego.v1

is_bot(actor) if {
	endswith(actor, "[bot]")
}

# G0: Spec approvals must include spec_owner and every flagged_concerns policy owner, bound to spec_commit_sha, no bots
deny_g0 contains msg if {
	req := input.required_spec_owner
	not has_valid_approval(req, input.spec_commit_sha)
	msg := sprintf("G0-001: missing valid human approval from spec_owner '%s' for commit '%s'", [req, input.spec_commit_sha])
}

deny_g0 contains msg if {
	some fc in input.flagged_concerns
	not has_valid_approval(fc.owner, input.spec_commit_sha)
	msg := sprintf("G0-002: missing valid human approval from policy owner '%s' for flagged concern '%s' on commit '%s'", [fc.owner, fc.id, input.spec_commit_sha])
}

deny_g0 contains msg if {
	some a in input.approvals
	is_bot(a.approver)
	msg := sprintf("G0-003: bot identity '%s' cannot approve specs", [a.approver])
}

has_valid_approval(role, sha) if {
	some a in input.approvals
	a.role == role
	a.commit_sha == sha
	a.decision == "approved"
	not is_bot(a.approver)
}

allow_g0 if {
	count(deny_g0) == 0
}

# Human Gate: Merge to main requires code_owner approval bound to commit_sha + G5 release record passed, no bots
deny_merge contains msg if {
	not input.g5_passed
	msg := "MERGE-001: cannot merge to main without G5 staging acceptance pass"
}

deny_merge contains msg if {
	not has_valid_approval(input.required_code_owner, input.commit_sha)
	msg := sprintf("MERGE-002: missing valid human code_owner ('%s') approval bound to commit '%s'", [input.required_code_owner, input.commit_sha])
}

deny_merge contains msg if {
	some a in input.approvals
	a.role == input.required_code_owner
	is_bot(a.approver)
	msg := sprintf("MERGE-003: bot identity '%s' cannot approve merge to main", [a.approver])
}

allow_merge if {
	count(deny_merge) == 0
}

# Human Gate: Production deploy requires named release_manager authorization bound to commit_sha, merged_to_main, and distinct person for elevated/regulated
deny_prod contains msg if {
	not input.merged_to_main
	msg := "PROD-001: commit must be merged to main before production deploy"
}

deny_prod contains msg if {
	not has_valid_approval(input.required_release_manager, input.commit_sha)
	msg := sprintf("PROD-002: missing valid human release_manager ('%s') authorization bound to commit '%s'", [input.required_release_manager, input.commit_sha])
}

deny_prod contains msg if {
	input.risk_tier in {"elevated", "regulated"}
	some m in input.approvals
	m.role == input.required_code_owner
	m.commit_sha == input.commit_sha
	some p in input.approvals
	p.role == input.required_release_manager
	p.commit_sha == input.commit_sha
	m.approver == p.approver
	msg := "PROD-003: elevated/regulated tier requires distinct human approvers for merge and production release"
}

allow_prod if {
	count(deny_prod) == 0
}
