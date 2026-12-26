package metafactory.manifest_phase3

import rego.v1

supported_profiles := {
	"batch-elt",
	"rag-agent",
	"streaming",
	"feature-pipeline",
	"ml-training",
}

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
	"streaming": {
		"ingestion-stream",
		"schema-registry",
		"stream-processor",
		"dlq-handler",
		"watermark-late-events",
		"dlp-pii-guard",
		"lineage-openlineage",
	},
	"feature-pipeline": {
		"feature-offline-store",
		"feature-online-store",
		"pit-join-engine",
		"feature-skew-monitor",
		"data-quality",
		"lineage-openlineage",
		"orchestrator-dagster",
	},
	"ml-training": {
		"dataset-splitter",
		"leakage-guard",
		"trainer-reproducible",
		"eval-model-metrics",
		"mlflow-lineage",
		"orchestrator-dagster",
	},
}

# P3-MANIFEST-001: Profile must be one of the 5 v1.0 profiles enabled in Phase 3
deny contains msg if {
	prof := input.spec.domain_profile
	not prof in supported_profiles
	msg := sprintf("P3-MANIFEST-001: domain_profile '%s' is not supported by Phase 3 blueprint", [prof])
}

# P3-MANIFEST-002: Every module must belong to the profile's bounded menu
deny contains msg if {
	prof := input.spec.domain_profile
	prof in supported_profiles
	allowed := profile_module_menu[prof]
	some m in input.spec.modules
	not m in allowed
	msg := sprintf("P3-MANIFEST-002: module '%s' is outside the bounded menu for profile '%s'", [m, prof])
}

# P3-MANIFEST-003: policy_owners must be non-empty
deny contains msg if {
	owners := input.spec.governance.approvers.policy_owners
	count(owners) == 0
	msg := "P3-MANIFEST-003: governance.approvers.policy_owners must list at least one human policy owner"
}

# P3-MANIFEST-004: confidential with masked staging_data requires recorded policy_owner approval
deny contains msg if {
	input.spec.governance.data_classification == "confidential"
	input.spec.targets.staging_data == "masked"
	not input.spec.targets.staging_data_exception.policy_owner
	msg := "P3-MANIFEST-004: confidential manifest with staging_data: masked requires recorded policy_owner approval"
}

# P3-MANIFEST-005: regulated classification mandates synthetic staging_data
deny contains msg if {
	input.spec.governance.data_classification == "regulated"
	input.spec.targets.staging_data != "synthetic"
	msg := "P3-MANIFEST-005: regulated data_classification requires staging_data: synthetic"
}

allow if {
	count(deny) == 0
}
