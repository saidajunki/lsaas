# policies/evolution.rego
# LSaaS Immune System - Evolution Policy
#
# Evaluates Evolution Proposals against:
# - Evolution level constraints (Level 1: auto-approve, Level 2: needs approval, Level 3: auto-deny)
# - Cost envelope checks
# - Change type classification
# - Evolution level reclassification (override Brain's self-declared level if too low)

package lsaas.evolution

import rego.v1

# -----------------------------------------------------------------------
# Change type classification sets
# -----------------------------------------------------------------------

level1_changes := {"scaleChange", "cacheAdjustment", "retryOptimization", "concurrencyAdjustment"}
level2_changes := {"dependencyUpdate", "schemaChange", "minorArchChange"}
level3_changes := {"iamExpansion", "dataEgress", "costSpikeChange", "securityBoundaryChange"}

# -----------------------------------------------------------------------
# Cost envelope check
# -----------------------------------------------------------------------

within_cost_envelope if {
    input.estimated_energy_cost + input.current_consumed <= input.total_budget
}

# -----------------------------------------------------------------------
# Decision: allow (Level 1 auto-approve)
# -----------------------------------------------------------------------

default allow := false

allow if {
    input.evolution_level == 1
    input.change_type in level1_changes
    within_cost_envelope
}

# -----------------------------------------------------------------------
# Decision: needs_approval (Level 2)
# -----------------------------------------------------------------------

default needs_approval := false

needs_approval if {
    input.evolution_level == 2
    input.change_type in level2_changes
    within_cost_envelope
}

# -----------------------------------------------------------------------
# Decision: deny (Level 3 or policy violations)
# -----------------------------------------------------------------------

default deny := false

deny if {
    input.evolution_level == 3
}

deny if {
    input.change_type in level3_changes
}

deny if {
    not within_cost_envelope
}

# -----------------------------------------------------------------------
# Evolution level reclassification
# Brain may self-declare a lower level than warranted by the change type.
# The Immune System overrides to the stricter (higher) level.
# -----------------------------------------------------------------------

default reclassified_level := 0

reclassified_level := 3 if {
    input.change_type in level3_changes
    input.evolution_level < 3
}

reclassified_level := 2 if {
    not input.change_type in level3_changes
    input.change_type in level2_changes
    input.evolution_level < 2
}

# -----------------------------------------------------------------------
# Violation details (structured reasons for denial)
# -----------------------------------------------------------------------

violations contains msg if {
    not within_cost_envelope
    msg := sprintf("コスト上限超過: 提案コスト %.2f + 消費済み %.2f > 予算 %.2f", [
        input.estimated_energy_cost, input.current_consumed, input.total_budget,
    ])
}

violations contains msg if {
    input.change_type in level3_changes
    msg := sprintf("Level 3 変更種別 '%s' は自動禁止", [input.change_type])
}

violations contains msg if {
    input.evolution_level == 3
    not input.change_type in level3_changes
    msg := sprintf("進化レベル 3 の提案は自動拒否: change_type='%s'", [input.change_type])
}

# -----------------------------------------------------------------------
# Classify a change type to its evolution level (independent lookup)
# -----------------------------------------------------------------------

default change_type_level := 0

change_type_level := 1 if {
    input.change_type in level1_changes
}

change_type_level := 2 if {
    input.change_type in level2_changes
}

change_type_level := 3 if {
    input.change_type in level3_changes
}
