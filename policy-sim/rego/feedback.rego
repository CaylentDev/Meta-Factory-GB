package metafactory.feedback

import rego.v1

required_sig_fields := {
	"blueprint_version",
	"profile",
	"gate_id",
	"failing_check_id",
	"error_class",
	"component",
}

forbidden_prose_keys := {
	"incident_prose",
	"raw_prose",
	"raw_text",
	"agent_summary",
	"free_text",
	"body",
	"message",
}

# FB-001: Reject any raw prose / free-text fields (anti-prompt-injection)
deny_payload contains msg if {
	some k, _ in input.payload
	k in forbidden_prose_keys
	msg := sprintf("FB-001: forbidden free-text/prose field '%s' rejected (deterministic signatures only)", [k])
}

# FB-002: Required top-level fields
deny_payload contains msg if {
	not input.payload.factory_id
	msg := "FB-002: missing factory_id"
}

deny_payload contains msg if {
	not input.payload.signature
	msg := "FB-003: missing deterministic signature object"
}

# FB-004: All 6 Contract C signature tuple fields must be non-empty strings
deny_payload contains msg if {
	sig := input.payload.signature
	some f in required_sig_fields
	not valid_sig_val(sig, f)
	msg := sprintf("FB-004: signature missing or empty required field '%s'", [f])
}

valid_sig_val(sig, f) if {
	is_string(sig[f])
	count(sig[f]) > 0
}

allow_payload if {
	count(deny_payload) == 0
}

# Decision on opening a draft L2 intent.md
# Input: { "distinct_factories": int, "threshold": int, "opened_this_week": int, "weekly_limit": int, "triage_required": bool }
deny_open contains msg if {
	input.distinct_factories < input.threshold
	msg := sprintf("FB-OPEN-001: distinct factories %v below threshold %v", [input.distinct_factories, input.threshold])
}

deny_open contains msg if {
	input.opened_this_week >= input.weekly_limit
	msg := sprintf("FB-OPEN-002: weekly auto-intent cap reached (%v/%v); queue for next ISO week", [input.opened_this_week, input.weekly_limit])
}

deny_open contains msg if {
	not input.triage_required
	msg := "FB-OPEN-003: every auto-opened L2 intent must carry triage_required: true"
}

allow_open if {
	count(deny_open) == 0
}
