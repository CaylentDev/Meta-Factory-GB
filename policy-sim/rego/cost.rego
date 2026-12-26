package metafactory.cost

import rego.v1

# COST-001: Single change exceeds per-factory per-change budget
block_reasons contains msg if {
	input.change_cost_usd > input.factory_budget_usd_per_change
	msg := sprintf("COST-001: change cost USD %.2f exceeds factory per-change budget USD %.2f for '%s'", [
		input.change_cost_usd,
		input.factory_budget_usd_per_change,
		input.factory_name,
	])
}

# COST-002: Runaway single change exceeds multiplier of per-change budget
block_reasons contains msg if {
	limit := input.factory_budget_usd_per_change * input.runaway_change_multiplier
	input.change_cost_usd > limit
	msg := sprintf("COST-002: runaway change cost USD %.2f exceeds %.1fx budget ceiling USD %.2f for '%s'", [
		input.change_cost_usd,
		input.runaway_change_multiplier,
		limit,
		input.factory_name,
	])
}

# COST-003: Factory monthly spend exceeds per-factory monthly cap
block_reasons contains msg if {
	input.factory_monthly_spend_usd > input.factory_monthly_cap_usd
	msg := sprintf("COST-003: factory '%s' monthly spend USD %.2f exceeds monthly cap USD %.2f", [
		input.factory_name,
		input.factory_monthly_spend_usd,
		input.factory_monthly_cap_usd,
	])
}

# COST-004: Fleet-wide monthly spend exceeds fleet monthly cap
block_reasons contains msg if {
	input.fleet_monthly_spend_usd > input.fleet_monthly_cap_usd
	msg := sprintf("COST-004: fleet monthly spend USD %.2f exceeds fleet monthly cap USD %.2f", [
		input.fleet_monthly_spend_usd,
		input.fleet_monthly_cap_usd,
	])
}

# COST-005: Cost controls may NEVER weaken security, policy, or eval gates
block_reasons contains msg if {
	count(input.requested_gate_relaxations) > 0
	msg := sprintf("COST-005: gate relaxation requested (%v) is forbidden; cost controls never weaken security or eval gates", [
		input.requested_gate_relaxations,
	])
}

# COST-WARN-001: Factory monthly spend approaching cap
flag_reasons contains msg if {
	input.factory_monthly_spend_usd <= input.factory_monthly_cap_usd
	warn_at := input.factory_monthly_cap_usd * input.flag_warning_ratio
	input.factory_monthly_spend_usd >= warn_at
	msg := sprintf("COST-WARN-001: factory '%s' monthly spend USD %.2f reached %.0f%% of monthly cap USD %.2f", [
		input.factory_name,
		input.factory_monthly_spend_usd,
		input.flag_warning_ratio * 100,
		input.factory_monthly_cap_usd,
	])
}

# COST-WARN-002: Fleet monthly spend approaching cap
flag_reasons contains msg if {
	input.fleet_monthly_spend_usd <= input.fleet_monthly_cap_usd
	warn_at := input.fleet_monthly_cap_usd * input.flag_warning_ratio
	input.fleet_monthly_spend_usd >= warn_at
	msg := sprintf("COST-WARN-002: fleet monthly spend USD %.2f reached %.0f%% of monthly cap USD %.2f", [
		input.fleet_monthly_spend_usd,
		input.flag_warning_ratio * 100,
		input.fleet_monthly_cap_usd,
	])
}

decision := "block" if {
	count(block_reasons) > 0
} else := "flag" if {
	count(flag_reasons) > 0
} else := "allow"

gates_weakened := false

allow if {
	decision == "allow"
}
