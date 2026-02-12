"""Property-based tests for LSaaS core data model serialization round-trip.

**Validates: Requirements 3.6, 7.4, 8.7**

Property 5: データシリアライズのラウンドトリップ
For any valid StructuralState, EnergyBudget, or EvolutionEntry,
serializing to JSON and deserializing back yields an object equal to the original.
"""

from hypothesis import given, settings
from hypothesis import strategies as st

from src.models import (
    EvolutionEntry,
    EnergyBreakdown,
    EnergyBudget,
    StructuralState,
    PolicyViolation,
    PolicyDecision,
)


# ---------------------------------------------------------------------------
# Custom Hypothesis strategies
# ---------------------------------------------------------------------------

# Finite floats that are JSON-safe (no NaN/Inf)
json_safe_float = st.floats(
    min_value=-1e10, max_value=1e10, allow_nan=False, allow_infinity=False
)

non_negative_float = st.floats(
    min_value=0.0, max_value=1e10, allow_nan=False, allow_infinity=False
)

# Simple JSON-serializable values for dict fields
json_primitive = st.one_of(
    st.text(min_size=0, max_size=50),
    st.integers(min_value=-1000, max_value=1000),
    json_safe_float,
    st.booleans(),
    st.none(),
)

json_dict = st.dictionaries(
    keys=st.text(min_size=1, max_size=20),
    values=json_primitive,
    max_size=5,
)

iso_timestamp = st.from_regex(
    r"20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z",
    fullmatch=True,
)

result_status = st.sampled_from(["success", "failed", "rejected"])

change_type_str = st.sampled_from([
    "scaleChange", "cacheAdjustment", "retryOptimization",
    "concurrencyAdjustment", "dependencyUpdate", "schemaChange",
    "minorArchChange", "iamExpansion", "dataEgress",
    "costSpikeChange", "securityBoundaryChange",
])


# --- Composite strategies ---

@st.composite
def evolution_entries(draw):
    return EvolutionEntry(
        id=draw(st.text(min_size=1, max_size=30)),
        timestamp=draw(iso_timestamp),
        change_type=draw(change_type_str),
        evolution_level=draw(st.sampled_from([1, 2, 3])),
        proposal_ref=draw(st.text(min_size=1, max_size=30)),
        before_snapshot=draw(json_dict),
        after_snapshot=draw(json_dict),
        trigger=draw(json_dict),
        energy_cost=draw(non_negative_float),
        result=draw(result_status),
    )


@st.composite
def energy_breakdowns(draw):
    return EnergyBreakdown(
        brain=draw(non_negative_float),
        body=draw(non_negative_float),
        nervous=draw(non_negative_float),
    )


@st.composite
def energy_budgets(draw):
    breakdown = draw(energy_breakdowns())
    consumed = breakdown.total_consumed()
    # total must be >= consumed so remaining is non-negative
    extra = draw(non_negative_float)
    total = consumed + extra
    remaining = total - consumed
    warning = draw(st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False))
    return EnergyBudget(
        total=total,
        consumed=consumed,
        remaining=remaining,
        breakdown=breakdown,
        warning_threshold_percent=warning,
    )


@st.composite
def structural_states(draw):
    return StructuralState(
        resources=draw(json_dict),
        metadata=draw(json_dict),
        timestamp=draw(iso_timestamp),
    )


@st.composite
def policy_violations(draw):
    return PolicyViolation(
        policy_name=draw(st.text(min_size=1, max_size=30)),
        proposal_detail=draw(st.text(min_size=0, max_size=100)),
        reason=draw(st.text(min_size=1, max_size=100)),
    )


@st.composite
def policy_decisions(draw):
    violations_list = draw(st.lists(policy_violations(), max_size=3))
    allowed = draw(st.booleans())
    override = draw(st.one_of(st.none(), st.sampled_from([1, 2, 3])))
    checked = draw(st.lists(json_dict, max_size=3))
    return PolicyDecision(
        allowed=allowed,
        evolution_level_override=override,
        checked_policies=checked,
        violations=violations_list,
    )


# ---------------------------------------------------------------------------
# Property 5: Serialization round-trip tests
# **Validates: Requirements 3.6, 7.4, 8.7**
# ---------------------------------------------------------------------------

class TestSerializationRoundTrip:
    """Property 5: データシリアライズのラウンドトリップ

    For any valid object, from_json(obj.to_json()) == obj.
    """

    @given(entry=evolution_entries())
    @settings(max_examples=100)
    def test_evolution_entry_json_round_trip(self, entry: EvolutionEntry):
        """**Validates: Requirements 7.4**"""
        restored = EvolutionEntry.from_json(entry.to_json())
        assert restored == entry

    @given(entry=evolution_entries())
    @settings(max_examples=100)
    def test_evolution_entry_dict_round_trip(self, entry: EvolutionEntry):
        """**Validates: Requirements 7.4**"""
        restored = EvolutionEntry.from_dict(entry.to_dict())
        assert restored == entry

    @given(budget=energy_budgets())
    @settings(max_examples=100)
    def test_energy_budget_json_round_trip(self, budget: EnergyBudget):
        """**Validates: Requirements 8.7**"""
        restored = EnergyBudget.from_json(budget.to_json())
        assert restored == budget

    @given(budget=energy_budgets())
    @settings(max_examples=100)
    def test_energy_budget_dict_round_trip(self, budget: EnergyBudget):
        """**Validates: Requirements 8.7**"""
        restored = EnergyBudget.from_dict(budget.to_dict())
        assert restored == budget

    @given(state=structural_states())
    @settings(max_examples=100)
    def test_structural_state_json_round_trip(self, state: StructuralState):
        """**Validates: Requirements 3.6**"""
        restored = StructuralState.from_json(state.to_json())
        assert restored == state

    @given(state=structural_states())
    @settings(max_examples=100)
    def test_structural_state_dict_round_trip(self, state: StructuralState):
        """**Validates: Requirements 3.6**"""
        restored = StructuralState.from_dict(state.to_dict())
        assert restored == state

    @given(violation=policy_violations())
    @settings(max_examples=100)
    def test_policy_violation_json_round_trip(self, violation: PolicyViolation):
        """**Validates: Requirements 5.4**"""
        restored = PolicyViolation.from_json(violation.to_json())
        assert restored == violation

    @given(decision=policy_decisions())
    @settings(max_examples=100)
    def test_policy_decision_json_round_trip(self, decision: PolicyDecision):
        """**Validates: Requirements 5.4**"""
        restored = PolicyDecision.from_json(decision.to_json())
        assert restored == decision
