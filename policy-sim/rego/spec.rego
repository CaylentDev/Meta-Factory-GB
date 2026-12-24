package metafactory.spec

import rego.v1

classification_rank := {
	"public": 0,
	"internal": 1,
	"confidential": 2,
	"regulated": 3,
}

# Section 4.1 & 4.2: Classification ceiling — no input or output in spec.yaml may exceed manifest data_classification
deny contains msg if {
	ceiling := input.manifest.spec.governance.data_classification
	ceiling_rank := classification_rank[ceiling]
	some ds in input.spec_contract.datasets.inputs
	ds_rank := classification_rank[ds.classification]
	ds_rank > ceiling_rank
	msg := sprintf("SPEC-001: input dataset '%s' classification '%s' exceeds factory manifest ceiling '%s'", [ds.name, ds.classification, ceiling])
}

deny contains msg if {
	ceiling := input.manifest.spec.governance.data_classification
	ceiling_rank := classification_rank[ceiling]
	some ds in input.spec_contract.datasets.outputs
	ds.classification
	ds_rank := classification_rank[ds.classification]
	ds_rank > ceiling_rank
	msg := sprintf("SPEC-002: output dataset '%s' classification '%s' exceeds factory manifest ceiling '%s'", [ds.name, ds.classification, ceiling])
}

# Risk tier consistency: spec risk_tier cannot be lower than manifest risk_tier
risk_rank := {
	"standard": 0,
	"elevated": 1,
	"regulated": 2,
}

deny contains msg if {
	m_tier := input.manifest.spec.governance.risk_tier
	s_tier := input.spec_contract.risk_tier
	risk_rank[s_tier] < risk_rank[m_tier]
	msg := sprintf("SPEC-003: spec risk_tier '%s' cannot be lower than manifest risk_tier '%s'", [s_tier, m_tier])
}

# Protected paths may never appear in spec allowed_paths
protected_prefixes := [
	".factory-lock.yaml",
	".copier-answers.yml",
	"REVIEW.md",
	"bands.yaml",
	".claude/",
	".github/",
	"platform/",
	"infra/",
	"devcontainer.json",
]

deny contains msg if {
	some p in input.spec_contract.allowed_paths
	some pref in protected_prefixes
	startswith(p, pref)
	msg := sprintf("SPEC-004: allowed_path '%s' overlaps protected path '%s'", [p, pref])
}

allow if {
	count(deny) == 0
}
