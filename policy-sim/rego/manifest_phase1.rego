package metafactory.manifest_phase1

import rego.v1

supported_profiles := {"batch-elt", "rag-agent"}

profile_module_menu := {
	"batch-elt": {
		"ingestion-batch",
		"transform-dbt",
		"data-quality",
		"lineage-openlineage",
		"orchestrator-dagster",
	},
	"rag-agent": {
		"ingestion-docs",
		"embedding-index",
		"retrieval-rag",
		"eval-rag",
		"dlp-pii-guard",
		"lineage-openlineage",
		"orchestrator-dagster",
	},
}

# P1-MANIFEST-001: Profile must be supported by Phase 1 blueprint (rejects unknown and valid-but-unavailable profiles like streaming)
deny contains msg if {
	prof := input.spec.domain_profile
	not prof in supported_profiles
	msg := sprintf("P1-MANIFEST-001: domain_profile '%s' is not supported by Phase 1 blueprint (supported: batch-elt, rag-agent)", [prof])
}

# P1-MANIFEST-002: Every module must belong to the profile's bounded menu
deny contains msg if {
	prof := input.spec.domain_profile
	prof in supported_profiles
	allowed := profile_module_menu[prof]
	some m in input.spec.modules
	not m in allowed
	msg := sprintf("P1-MANIFEST-002: module '%s' is outside the bounded menu for profile '%s'", [m, prof])
}

# P1-MANIFEST-003: policy_owners must be non-empty
deny contains msg if {
	owners := input.spec.governance.approvers.policy_owners
	count(owners) == 0
	msg := "P1-MANIFEST-003: governance.approvers.policy_owners must list at least one human policy owner"
}

# P1-MANIFEST-004: confidential with masked staging_data requires an approved masking standard / policy_owner exception
deny contains msg if {
	input.spec.governance.data_classification == "confidential"
	input.spec.targets.staging_data == "masked"
	not input.spec.targets.staging_data_exception.policy_owner
	msg := "P1-MANIFEST-004: confidential manifest with staging_data: masked requires recorded policy_owner approval"
}

allow if {
	count(deny) == 0
}
