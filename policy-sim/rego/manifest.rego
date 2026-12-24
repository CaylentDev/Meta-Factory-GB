package metafactory.manifest

import rego.v1

is_bot(identity) if {
	endswith(identity, "[bot]")
}

# Section 4.1: regulated mandates staging_data == synthetic unless policy-owner exception + active ZDR endpoint
deny contains msg if {
	input.spec.governance.data_classification == "regulated"
	input.spec.targets.staging_data == "masked"
	not valid_regulated_masked_exception
	msg := "MANIFEST-001: regulated data_classification mandates staging_data: synthetic (masked requires recorded policy_owner exception and zdr_endpoint_active: true)"
}

valid_regulated_masked_exception if {
	exc := input.spec.targets.staging_data_exception
	exc.policy_owner != ""
	not is_bot(exc.policy_owner)
	exc.zdr_endpoint_active == true
}

# Section 4.1: no approver may be a bot identity
deny contains msg if {
	approvers := input.spec.governance.approvers
	some role in ["spec_owner", "code_owners", "release_manager"]
	id := approvers[role]
	is_bot(id)
	msg := sprintf("MANIFEST-002: approver role %s cannot be a bot identity (%s)", [role, id])
}

deny contains msg if {
	some owner in input.spec.governance.approvers.policy_owners
	is_bot(owner)
	msg := sprintf("MANIFEST-002: policy_owner cannot be a bot identity (%s)", [owner])
}

# Section 4.1: elevated and regulated risk tiers require distinct code_owners and release_manager roles
deny contains msg if {
	input.spec.governance.risk_tier in {"elevated", "regulated"}
	approvers := input.spec.governance.approvers
	approvers.code_owners == approvers.release_manager
	msg := "MANIFEST-003: elevated/regulated risk_tier requires code_owners and release_manager to be distinct roles"
}

allow if {
	count(deny) == 0
}
