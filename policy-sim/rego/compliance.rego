package metafactory.compliance

import rego.v1

required_artifacts := {
	"factory-manifest.yaml",
	".factory-lock.yaml",
	".copier-answers.yml",
	"sbom.cdx.json",
	"slsa-provenance.json",
	"opa-policy-report.json",
	"gate-approvals.json",
	"drift-status.json",
}

required_gate_stages := {
	"G0",
	"G1",
	"G2",
	"G3",
	"G4",
	"G5",
	"human_merge",
	"human_prod",
}

# COMP-001: evidence-pack-manifest.json must be present
deny contains msg if {
	not input.manifest_present
	msg := "COMP-001: evidence-pack-manifest.json is missing"
}

# COMP-002: Every required artifact must be present in the pack
deny contains msg if {
	some art in required_artifacts
	not art in input.present_artifacts
	msg := sprintf("COMP-002: required compliance artifact '%s' is missing from evidence pack", [art])
}

# COMP-003: Every listed artifact's recomputed SHA-256 must match evidence-pack-manifest.json
deny contains msg if {
	some art, expected_sha in input.manifest_hashes
	actual_sha := object.get(input.recomputed_hashes, art, "")
	actual_sha != expected_sha
	msg := sprintf("COMP-003: tamper detected for '%s' (expected %s, got %s)", [art, expected_sha, actual_sha])
}

# COMP-004: Unlisted extra files in the evidence pack directory are rejected
deny contains msg if {
	some extra in input.unlisted_files
	msg := sprintf("COMP-004: unlisted file '%s' found in evidence pack directory", [extra])
}

# COMP-005: All required G0-G5 and human merge/prod approval stages must be recorded
deny contains msg if {
	some stage in required_gate_stages
	not object.get(input.gate_approvals, stage, false)
	msg := sprintf("COMP-005: required gate/approval stage '%s' missing from gate-approvals.json", [stage])
}

allow if {
	count(deny) == 0
}
