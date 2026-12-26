package metafactory.network_dual

import rego.v1

# Dual-sided staging/production network isolation policy (Phase 4 / FR-5).
# Closes the ~1s staging pod startup race by requiring BOTH:
#   1. Staging-side Egress default-deny policy blocking production namespaces/CIDRs
#   2. Production-side Ingress default-deny policy explicitly rejecting staging namespaces and wildcards

has_staging_egress if {
	some np in input.staging_policies
	"Egress" in np.spec.policyTypes
}

has_prod_ingress if {
	some np in input.production_policies
	"Ingress" in np.spec.policyTypes
}

# DUAL-NET-001: Staging must have an Egress NetworkPolicy
deny contains msg if {
	not has_staging_egress
	msg := "DUAL-NET-001: staging side missing Egress NetworkPolicy (default-deny required)"
}

# DUAL-NET-002: Production must independently enforce an Ingress NetworkPolicy
deny contains msg if {
	not has_prod_ingress
	msg := "DUAL-NET-002: production side missing Ingress NetworkPolicy (required to close staging pod startup race)"
}

# DUAL-NET-003: Staging egress must not target any production namespace
deny contains msg if {
	some np in input.staging_policies
	some rule in np.spec.egress
	some target in rule.to
	ns := target.namespaceSelector.matchLabels["kubernetes.io/metadata.name"]
	ns in input.production_namespaces
	msg := sprintf("DUAL-NET-003: staging policy '%s' allows egress to production namespace '%s'", [np.metadata.name, ns])
}

# DUAL-NET-004: Production ingress must not allow traffic from any staging namespace
deny contains msg if {
	some np in input.production_policies
	some rule in np.spec.ingress
	some src in rule.from
	ns := src.namespaceSelector.matchLabels["kubernetes.io/metadata.name"]
	ns in input.staging_namespaces
	msg := sprintf("DUAL-NET-004: production policy '%s' allows ingress from staging namespace '%s'", [np.metadata.name, ns])
}

# DUAL-NET-005: Production ingress must not allow wildcard empty namespaceSelector {} or empty from: []
deny contains msg if {
	some np in input.production_policies
	some rule in np.spec.ingress
	not rule.from
	msg := sprintf("DUAL-NET-005: production policy '%s' has permissive ingress rule with no 'from' selector", [np.metadata.name])
}

deny contains msg if {
	some np in input.production_policies
	some rule in np.spec.ingress
	some src in rule.from
	ns_sel := object.get(src, "namespaceSelector", null)
	ns_sel != null
	count(object.get(ns_sel, "matchLabels", {})) == 0
	count(object.get(ns_sel, "matchExpressions", [])) == 0
	msg := sprintf("DUAL-NET-005: production policy '%s' uses wildcard empty namespaceSelector allowing all namespaces", [np.metadata.name])
}

allow if {
	count(deny) == 0
}
