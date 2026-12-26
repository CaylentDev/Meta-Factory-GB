package metafactory.rollout

import rego.v1

ring_order := {
	"ring-0": 0,
	"ring-1": 1,
	"ring-2": 2,
	"ring-3": 3,
}

prev_ring_of := {
	"ring-1": "ring-0",
	"ring-2": "ring-1",
	"ring-3": "ring-2",
}

# ROLL-001: Release candidate must be eligible before any ring rollout
deny contains msg if {
	not input.release_eligible
	msg := "ROLL-001: release candidate is not eligible (Full tier + approval required)"
}

# ROLL-002: Unknown target ring
deny contains msg if {
	not ring_order[input.target_ring] >= 0
	msg := sprintf("ROLL-002: unknown target ring '%s'", [input.target_ring])
}

# ROLL-003: Ring N (N > 0) requires Ring N-1 to be upgraded, green, and soak-satisfied (no skipping rings!)
deny contains msg if {
	prev := prev_ring_of[input.target_ring]
	not input.ring_status[prev].upgraded
	msg := sprintf("ROLL-003: cannot promote to '%s' before '%s' is upgraded (no skipping rings)", [input.target_ring, prev])
}

deny contains msg if {
	prev := prev_ring_of[input.target_ring]
	input.ring_status[prev].upgraded
	not input.ring_status[prev].green
	msg := sprintf("ROLL-004: cannot promote to '%s' while '%s' is not green", [input.target_ring, prev])
}

deny contains msg if {
	prev := prev_ring_of[input.target_ring]
	input.ring_status[prev].upgraded
	input.ring_status[prev].green
	input.ring_status[prev].consecutive_green_runs < input.required_soak_runs
	msg := sprintf("ROLL-005: '%s' soak unsatisfied (%v/%v consecutive green runs)", [prev, input.ring_status[prev].consecutive_green_runs, input.required_soak_runs])
}

# ROLL-006: Ring 3 (elevated/regulated) requires explicit human policy-owner sign-off
deny contains msg if {
	input.target_ring == "ring-3"
	not input.ring3_policy_owner_signed_off
	msg := "ROLL-006: Ring 3 (elevated/regulated) promotion requires human policy-owner sign-off"
}

allow if {
	count(deny) == 0
}
