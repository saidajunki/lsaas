"""Property-based and unit tests for the Immune System (constraint engine).

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.7**

Property 7: ポリシー評価と違反詳細
Property 8: 進化レベル制約
Property 9: 進化レベル再分類
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from src.immune.engine import (
    ImmuneSystem,
    LEVEL1_CHANGES,
    LEVEL2_CHANGES,
    LEVEL3_CHANGES,
)
from src.models import ChangeType, EvolutionLevel


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _immune() -> ImmuneSystem:
    """Create an ImmuneSystem in local fallback mode (no OPA needed)."""
    return ImmuneSystem(use_local_fallback=True)


ALL_CHANGE_TYPES: list[str] = [ct.value for ct in ChangeType]

# Hypothesis strategies
level1_change_type = st.sampled_from(sorted(LEVEL1_CHANGES))
level2_change_type = st.sampled_from(sorted(LEVEL2_CHANGES))
level3_change_type = st.sampled_from(sorted(LEVEL3_CHANGES))
any_change_type = st.sampled_from(ALL_CHANGE_TYPES)

non_negative_float = st.floats(min_value=0.0, max_value=1e6, allow_nan=False, allow_infinity=False)
positive_float = st.floats(min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False)
evolution_level = st.sampled_from([1, 2, 3])


# ---------------------------------------------------------------------------
# Property 7: ポリシー評価と違反詳細
# For any proposal, Immune System returns allow or deny.
# On denial, the response contains structured violation details.
# **Validates: Requirements 5.1, 5.4**
# ---------------------------------------------------------------------------

class TestProperty7PolicyEvaluationAndViolations:
    """Property 7: ポリシー評価と違反詳細"""

    @given(
        change_type=any_change_type,
        level=evolution_level,
        cost=non_negative_float,
        consumed=non_negative_float,
        budget=non_negative_float,
    )
    @settings(max_examples=100)
    def test_evaluation_returns_policy_decision(
        self, change_type, level, cost, consumed, budget
    ):
        """**Validates: Requirements 5.1**

        For any proposal, evaluate_proposal returns a PolicyDecision
        with allowed (bool), checked_policies (list), and violations (list).
        """
        immune = _immune()
        proposal = {
            "evolution_level": level,
            "change_type": change_type,
            "estimated_energy_cost": cost,
        }
        energy = {"current_consumed": consumed, "total_budget": budget}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        assert isinstance(decision.allowed, bool)
        assert isinstance(decision.checked_policies, list)
        assert isinstance(decision.violations, list)

    @given(
        change_type=any_change_type,
        level=evolution_level,
        cost=non_negative_float,
        consumed=non_negative_float,
        budget=non_negative_float,
    )
    @settings(max_examples=100)
    def test_denied_proposals_have_violation_details(
        self, change_type, level, cost, consumed, budget
    ):
        """**Validates: Requirements 5.4**

        When a proposal is denied, the response includes structured
        violation details with policy_name, proposal_detail, and reason.
        """
        immune = _immune()
        proposal = {
            "evolution_level": level,
            "change_type": change_type,
            "estimated_energy_cost": cost,
        }
        energy = {"current_consumed": consumed, "total_budget": budget}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        if not decision.allowed:
            # Denied proposals must have at least one violation OR be held for approval
            has_violations = len(decision.violations) > 0
            is_needs_approval = any(
                p.get("result") == "needs_approval" for p in decision.checked_policies
            )
            is_default_deny = any(
                p.get("result") == "fail" and p.get("name") == "default-deny"
                for p in decision.checked_policies
            )
            assert has_violations or is_needs_approval or is_default_deny

            # Each violation has required fields
            for v in decision.violations:
                assert hasattr(v, "policy_name") and v.policy_name
                assert hasattr(v, "reason") and v.reason


# ---------------------------------------------------------------------------
# Property 8: 進化レベル制約
# Level 1 changes → auto-approve (if within cost envelope)
# Level 3 changes → auto-deny
# Cost overrun → deny
# **Validates: Requirements 5.2, 5.3**
# ---------------------------------------------------------------------------

class TestProperty8EvolutionLevelConstraints:
    """Property 8: 進化レベル制約"""

    @given(
        change_type=level1_change_type,
        cost=st.floats(min_value=0.0, max_value=10.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_level1_auto_approved_within_budget(self, change_type, cost):
        """**Validates: Requirements 5.2**

        Level 1 change types with evolution_level=1 and within cost envelope
        are automatically approved.
        """
        immune = _immune()
        budget = cost + 100.0  # plenty of budget
        proposal = {
            "evolution_level": 1,
            "change_type": change_type,
            "estimated_energy_cost": cost,
        }
        energy = {"current_consumed": 0.0, "total_budget": budget}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        assert decision.allowed is True

    @given(
        change_type=level3_change_type,
        level=evolution_level,
        cost=non_negative_float,
    )
    @settings(max_examples=100)
    def test_level3_change_types_auto_denied(self, change_type, level, cost):
        """**Validates: Requirements 5.2**

        Level 3 change types are always denied regardless of declared level.
        """
        immune = _immune()
        proposal = {
            "evolution_level": level,
            "change_type": change_type,
            "estimated_energy_cost": cost,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1e9}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        assert decision.allowed is False

    @given(
        change_type=any_change_type,
        level=evolution_level,
        extra_cost=positive_float,
    )
    @settings(max_examples=100)
    def test_cost_overrun_denied(self, change_type, level, extra_cost):
        """**Validates: Requirements 5.3**

        When estimated cost + consumed exceeds budget, proposal is denied.
        """
        immune = _immune()
        consumed = 50.0
        budget = 50.0  # exactly at limit
        proposal = {
            "evolution_level": level,
            "change_type": change_type,
            "estimated_energy_cost": extra_cost,  # any positive → over budget
        }
        energy = {"current_consumed": consumed, "total_budget": budget}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        assert decision.allowed is False
        # Should have a cost violation
        cost_violations = [
            v for v in decision.violations if "コスト上限超過" in v.reason
        ]
        assert len(cost_violations) >= 1


# ---------------------------------------------------------------------------
# Property 9: 進化レベル再分類
# When Brain's self-declared level is LOWER than what the change type warrants,
# the Immune System overrides to the stricter level.
# **Validates: Requirements 5.7**
# ---------------------------------------------------------------------------

class TestProperty9EvolutionLevelReclassification:
    """Property 9: 進化レベル再分類"""

    @given(change_type=level3_change_type)
    @settings(max_examples=100)
    def test_level3_change_declared_as_level1_reclassified(self, change_type):
        """**Validates: Requirements 5.7**

        If Brain declares Level 1 but change type is Level 3,
        Immune System overrides to Level 3.
        """
        immune = _immune()
        proposal = {
            "evolution_level": 1,
            "change_type": change_type,
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        assert decision.evolution_level_override == 3
        assert decision.allowed is False

    @given(change_type=level3_change_type)
    @settings(max_examples=100)
    def test_level3_change_declared_as_level2_reclassified(self, change_type):
        """**Validates: Requirements 5.7**

        If Brain declares Level 2 but change type is Level 3,
        Immune System overrides to Level 3.
        """
        immune = _immune()
        proposal = {
            "evolution_level": 2,
            "change_type": change_type,
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        assert decision.evolution_level_override == 3

    @given(change_type=level2_change_type)
    @settings(max_examples=100)
    def test_level2_change_declared_as_level1_reclassified(self, change_type):
        """**Validates: Requirements 5.7**

        If Brain declares Level 1 but change type is Level 2,
        Immune System overrides to Level 2.
        """
        immune = _immune()
        proposal = {
            "evolution_level": 1,
            "change_type": change_type,
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        assert decision.evolution_level_override == 2
        # Should NOT be auto-approved since effective level is 2
        assert decision.allowed is False

    @given(
        change_type=any_change_type,
    )
    @settings(max_examples=100)
    def test_no_reclassification_when_level_matches_or_higher(self, change_type):
        """**Validates: Requirements 5.7**

        When Brain's declared level matches or exceeds the change type's
        required level, no reclassification occurs.
        """
        immune = _immune()
        classified = immune.classify_evolution_level(change_type)

        proposal = {
            "evolution_level": classified,  # exact match
            "change_type": change_type,
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        import asyncio
        decision = asyncio.get_event_loop().run_until_complete(
            immune.evaluate_proposal(proposal, energy)
        )

        # No override needed when declared level matches classified level
        assert decision.evolution_level_override is None

    @given(change_type=any_change_type)
    @settings(max_examples=100)
    def test_classify_evolution_level_consistency(self, change_type):
        """**Validates: Requirements 5.7**

        classify_evolution_level returns 1, 2, or 3 for all known change types.
        """
        immune = _immune()
        level = immune.classify_evolution_level(change_type)
        assert level in (1, 2, 3)

        if change_type in LEVEL1_CHANGES:
            assert level == 1
        elif change_type in LEVEL2_CHANGES:
            assert level == 2
        elif change_type in LEVEL3_CHANGES:
            assert level == 3


# ---------------------------------------------------------------------------
# Unit tests: OPA connection failure fallback & specific violation scenarios
# **Validates: Requirements 5.4**
# ---------------------------------------------------------------------------

class TestImmuneSystemUnitTests:
    """Unit tests for Immune System edge cases."""

    def _run(self, coro):
        """Helper to run async coroutines in sync tests."""
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()

    def test_opa_connection_failure_holds_all_proposals(self):
        """**Validates: Requirements 5.4**

        When OPA is unreachable, all proposals are held (not approved).
        """
        immune = ImmuneSystem(
            opa_url="http://localhost:99999",  # unreachable
            use_local_fallback=False,
        )
        proposal = {
            "evolution_level": 1,
            "change_type": "scaleChange",
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        decision = self._run(immune.evaluate_proposal(proposal, energy))

        assert decision.allowed is False
        assert len(decision.violations) >= 1
        assert any("OPA 接続失敗" in v.reason for v in decision.violations)

    def test_iam_expansion_denied_with_violation_detail(self):
        """Specific scenario: IAM expansion is always denied with clear reason."""
        immune = _immune()
        proposal = {
            "evolution_level": 1,
            "change_type": "iamExpansion",
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        decision = self._run(immune.evaluate_proposal(proposal, energy))

        assert decision.allowed is False
        assert any("自動禁止" in v.reason for v in decision.violations)

    def test_data_egress_denied(self):
        """Specific scenario: data egress is always denied."""
        immune = _immune()
        proposal = {
            "evolution_level": 2,
            "change_type": "dataEgress",
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        decision = self._run(immune.evaluate_proposal(proposal, energy))

        assert decision.allowed is False

    def test_cost_exactly_at_limit_allowed(self):
        """Edge case: cost exactly at budget limit should be allowed (for Level 1)."""
        immune = _immune()
        proposal = {
            "evolution_level": 1,
            "change_type": "scaleChange",
            "estimated_energy_cost": 50.0,
        }
        energy = {"current_consumed": 50.0, "total_budget": 100.0}

        decision = self._run(immune.evaluate_proposal(proposal, energy))

        assert decision.allowed is True

    def test_cost_one_cent_over_limit_denied(self):
        """Edge case: cost just over budget limit should be denied."""
        immune = _immune()
        proposal = {
            "evolution_level": 1,
            "change_type": "scaleChange",
            "estimated_energy_cost": 50.01,
        }
        energy = {"current_consumed": 50.0, "total_budget": 100.0}

        decision = self._run(immune.evaluate_proposal(proposal, energy))

        assert decision.allowed is False

    def test_level2_change_not_auto_approved(self):
        """Level 2 changes with level=2 are held for approval, not auto-approved."""
        immune = _immune()
        proposal = {
            "evolution_level": 2,
            "change_type": "dependencyUpdate",
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        decision = self._run(immune.evaluate_proposal(proposal, energy))

        assert decision.allowed is False
        assert any(
            p.get("result") == "needs_approval" for p in decision.checked_policies
        )

    def test_security_boundary_change_reclassified_to_level3(self):
        """Security boundary change declared as Level 1 gets reclassified to Level 3."""
        immune = _immune()
        proposal = {
            "evolution_level": 1,
            "change_type": "securityBoundaryChange",
            "estimated_energy_cost": 0.01,
        }
        energy = {"current_consumed": 0.0, "total_budget": 1000.0}

        decision = self._run(immune.evaluate_proposal(proposal, energy))

        assert decision.allowed is False
        assert decision.evolution_level_override == 3
