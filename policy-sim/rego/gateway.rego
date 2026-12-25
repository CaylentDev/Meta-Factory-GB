package metafactory.gateway

import rego.v1

# Input shape:
# {
#   "data_classification": "confidential" | "regulated" | ...,
#   "gateway": {
#     "endpoint": "https://...",
#     "zero_data_retention": true,
#     "dlp_scrubbing": { "enabled": true, "scopes": ["prompts", "tool_results", "attachments"] }
#   }
# }

restricted_tiers := {"confidential", "regulated"}

# GW-001: confidential and regulated factories require zero_data_retention == true
deny contains msg if {
	input.data_classification in restricted_tiers
	not input.gateway.zero_data_retention
	msg := sprintf("GW-001: data_classification '%s' mandates model gateway zero_data_retention: true", [input.data_classification])
}

# GW-002: confidential and regulated factories require DLP/PII scrubbing enabled
deny contains msg if {
	input.data_classification in restricted_tiers
	not input.gateway.dlp_scrubbing.enabled
	msg := sprintf("GW-002: data_classification '%s' mandates model gateway dlp_scrubbing.enabled: true", [input.data_classification])
}

# GW-003: DLP scrubbing must cover prompts, tool_results, and attachments
required_dlp_scopes := {"prompts", "tool_results", "attachments"}

deny contains msg if {
	input.data_classification in restricted_tiers
	input.gateway.dlp_scrubbing.enabled == true
	some sc in required_dlp_scopes
	not sc in input.gateway.dlp_scrubbing.scopes
	msg := sprintf("GW-003: model gateway dlp_scrubbing.scopes missing required scope '%s'", [sc])
}

allow if {
	count(deny) == 0
}
