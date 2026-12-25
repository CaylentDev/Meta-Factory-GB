package metafactory.network

import rego.v1

# Input shape:
# {
#   "environment": "staging",
#   "network_policies": [ { "metadata": {"name": ..., "namespace": ...}, "spec": { "policyTypes": [...], "egress": [...] } } ],
#   "production_namespaces": ["prod", "production", "prod-data"],
#   "production_cidrs": ["10.200.0.0/16", "10.201.0.0/16"]
# }

# NET-001: Staging must define at least one Egress NetworkPolicy (default-deny baseline)
deny contains msg if {
	input.environment == "staging"
	not has_egress_policy
	msg := "NET-001: staging environment missing Kubernetes NetworkPolicy with policyTypes containing Egress (default-deny required)"
}

has_egress_policy if {
	some np in input.network_policies
	"Egress" in np.spec.policyTypes
}

# NET-002: No egress rule may target a production namespace
deny contains msg if {
	some np in input.network_policies
	some rule in np.spec.egress
	some target in rule.to
	ns := target.namespaceSelector.matchLabels["kubernetes.io/metadata.name"]
	ns in input.production_namespaces
	msg := sprintf("NET-002: staging NetworkPolicy '%s' allows egress to production namespace '%s'", [np.metadata.name, ns])
}

# NET-003: No egress rule may target a production data-store label
deny contains msg if {
	some np in input.network_policies
	some rule in np.spec.egress
	some target in rule.to
	target.podSelector.matchLabels.tier == "prod-datastore"
	msg := sprintf("NET-003: staging NetworkPolicy '%s' allows egress to prod-datastore pods", [np.metadata.name])
}

# NET-004: No egress ipBlock may match a production CIDR or unrestricted 0.0.0.0/0
deny contains msg if {
	some np in input.network_policies
	some rule in np.spec.egress
	some target in rule.to
	cidr := target.ipBlock.cidr
	bad_cidr(cidr)
	msg := sprintf("NET-004: staging NetworkPolicy '%s' allows forbidden egress CIDR '%s'", [np.metadata.name, cidr])
}

bad_cidr(cidr) if {
	cidr == "0.0.0.0/0"
}

bad_cidr(cidr) if {
	some pc in input.production_cidrs
	cidr == pc
}

allow if {
	count(deny) == 0
}
