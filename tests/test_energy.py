"""Property-based tests and unit tests for the Energy Manager.

**Validates: Requirements 8.2, 8.6**

Property 14: エネルギー層別追跡の整合性
  For any consumption event, remaining == total - consumed,
  and breakdown.brain + breakdown.body + breakdown.nervous == consumed.

Property 16: 低エネルギー時の活動制限
  For any Living_Service, if energy remaining is at or below the warning
  threshold percentage, is_low_energy() returns True.
"""

from __future__ import annotations

import math

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from src.energy.manager import EnergyManager, VALID_LAYERS
from src.models import EnergyBudget, EnergyBreakdown


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

non_negative_float = st.floats(
    min_value=0.0, max_value=1e6, allow_nan=False, allow_infinity=False
)

positive_float = st.floats(
    min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False
)

layer_strategy = st.sampled_from(list(VALID_LAYERS))

warning_threshold = st.floats(
    min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
)

service_name = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="-_"),
    min_size=1,
    max_size=20,
)


@st.composite
def consumption_events(draw):
    """Generate a sequence of consumption events that stay within budget."""
    total = draw(st.floats(min_value=1.0, max_value=1e6, allow_nan=False, allow_infinity=False))
    threshold = draw(warning_threshold)
    n_events = draw(st.integers(min_value=1, max_value=10))

    events = []
    budget_left = total
    for _ in range(n_events):
        if budget_left <= 0.001:
            break
        amount = draw(st.floats(
            min_value=0.0,
            max_value=budget_left,
            allow_nan=False,
            allow_infinity=False,
        ))
        layer = draw(layer_strategy)
        events.append((amount, layer))
        budget_left -= amount

    return total, threshold, events


# ---------------------------------------------------------------------------
# Property 14: エネルギー層別追跡の整合性
# **Validates: Requirements 8.2**
# ---------------------------------------------------------------------------

class TestEnergyTrackingIntegrity:
    """Property 14: エネルギー層別追跡の整合性

    For any consumption event, remaining == total - consumed,
    and breakdown total == consumed.
    """

    @given(data=consumption_events())
    @settings(max_examples=200)
    def test_invariants_hold_after_consumption_sequence(self, data):
        """**Validates: Requirements 8.2**

        After any sequence of consume() calls:
          - remaining == total - consumed
          - breakdown.brain + breakdown.body + breakdown.nervous == consumed
        """
        total, threshold, events = data
        assume(len(events) > 0)

        em = EnergyManager()
        em.set_budget("svc", total, warning_threshold_percent=threshold)

        for amount, layer in events:
            budget = em.consume("svc", amount, layer)

            # Invariant 1: remaining == total - consumed
            assert math.isclose(
                budget.remaining,
                budget.total - budget.consumed,
                rel_tol=1e-9,
                abs_tol=1e-12,
            ), (
                f"remaining ({budget.remaining}) != "
                f"total ({budget.total}) - consumed ({budget.consumed})"
            )

            # Invariant 2: breakdown sum == consumed
            breakdown_sum = (
                budget.breakdown.brain
                + budget.breakdown.body
                + budget.breakdown.nervous
            )
            assert math.isclose(
                breakdown_sum,
                budget.consumed,
                rel_tol=1e-9,
                abs_tol=1e-12,
            ), (
                f"breakdown sum ({breakdown_sum}) != consumed ({budget.consumed})"
            )

    @given(
        total=positive_float,
        amount=non_negative_float,
        layer=layer_strategy,
    )
    @settings(max_examples=200)
    def test_single_consume_invariants(self, total, amount, layer):
        """**Validates: Requirements 8.2**

        A single consume() call maintains both invariants.
        """
        assume(amount <= total)

        em = EnergyManager()
        em.set_budget("svc", total)
        budget = em.consume("svc", amount, layer)

        assert math.isclose(budget.remaining, budget.total - budget.consumed, rel_tol=1e-9, abs_tol=1e-12)
        assert math.isclose(
            budget.breakdown.brain + budget.breakdown.body + budget.breakdown.nervous,
            budget.consumed,
            rel_tol=1e-9,
            abs_tol=1e-12,
        )

    @given(
        total=positive_float,
        amount=non_negative_float,
        layer=layer_strategy,
    )
    @settings(max_examples=100)
    def test_consume_only_affects_specified_layer(self, total, amount, layer):
        """**Validates: Requirements 8.2**

        A consume() call only increases the specified layer's breakdown.
        """
        assume(amount <= total)

        em = EnergyManager()
        em.set_budget("svc", total)
        budget_before = em.get_budget("svc")
        budget_after = em.consume("svc", amount, layer)

        for l in VALID_LAYERS:
            before_val = getattr(budget_before.breakdown, l)
            after_val = getattr(budget_after.breakdown, l)
            if l == layer:
                assert math.isclose(after_val, before_val + amount, rel_tol=1e-9, abs_tol=1e-12)
            else:
                assert math.isclose(after_val, before_val, rel_tol=1e-9, abs_tol=1e-12)


# ---------------------------------------------------------------------------
# Property 16: 低エネルギー時の活動制限
# **Validates: Requirements 8.6**
# ---------------------------------------------------------------------------

class TestLowEnergyDetection:
    """Property 16: 低エネルギー時の活動制限

    For any Living_Service, if energy remaining percentage is below the
    warning threshold, is_low_energy() returns True.
    """

    @given(
        total=positive_float,
        threshold=st.floats(min_value=1.0, max_value=99.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=200)
    def test_low_energy_when_below_threshold(self, total, threshold):
        """**Validates: Requirements 8.6**

        When remaining percentage < threshold, is_low_energy() is True.
        """
        em = EnergyManager()
        em.set_budget("svc", total, warning_threshold_percent=threshold)

        # Consume enough to push remaining below threshold
        # remaining_pct = remaining / total * 100
        # We want remaining_pct < threshold
        # So remaining < total * threshold / 100
        # consumed > total - total * threshold / 100 = total * (1 - threshold/100)
        min_consume = total * (1.0 - threshold / 100.0)
        # Consume a tiny bit more than the minimum to be strictly below
        consume_amount = min(min_consume + 0.001, total)

        em.consume("svc", consume_amount, "brain")
        assert em.is_low_energy("svc") is True

    @given(
        total=positive_float,
        threshold=st.floats(min_value=1.0, max_value=99.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=200)
    def test_not_low_energy_when_above_threshold(self, total, threshold):
        """**Validates: Requirements 8.6**

        When remaining percentage >= threshold, is_low_energy() is False.
        """
        em = EnergyManager()
        em.set_budget("svc", total, warning_threshold_percent=threshold)

        # With zero consumption, remaining == total, so remaining_pct == 100%
        # This is above any threshold < 100
        assert em.is_low_energy("svc") is False

    @given(total=positive_float)
    @settings(max_examples=100)
    def test_fully_depleted_is_low_energy(self, total):
        """**Validates: Requirements 8.6**

        When all energy is consumed, is_low_energy() is True
        (for any positive threshold).
        """
        em = EnergyManager()
        em.set_budget("svc", total, warning_threshold_percent=1.0)
        em.consume("svc", total, "body")

        assert em.is_low_energy("svc") is True

    def test_zero_total_is_low_energy(self):
        """**Validates: Requirements 8.6**

        A budget with total=0 is always low energy.
        """
        em = EnergyManager()
        em.set_budget("svc", 0.0)
        assert em.is_low_energy("svc") is True


# ---------------------------------------------------------------------------
# Unit tests for EnergyManager edge cases
# ---------------------------------------------------------------------------

class TestEnergyManagerUnit:
    """Unit tests for EnergyManager edge cases and error handling."""

    def test_set_budget_creates_fresh_budget(self):
        em = EnergyManager()
        budget = em.set_budget("svc", 100.0, warning_threshold_percent=25.0)
        assert budget.total == 100.0
        assert budget.consumed == 0.0
        assert budget.remaining == 100.0
        assert budget.breakdown.brain == 0.0
        assert budget.breakdown.body == 0.0
        assert budget.breakdown.nervous == 0.0
        assert budget.warning_threshold_percent == 25.0

    def test_set_budget_negative_total_raises(self):
        em = EnergyManager()
        with pytest.raises(ValueError, match="non-negative"):
            em.set_budget("svc", -10.0)

    def test_get_budget_missing_raises(self):
        em = EnergyManager()
        with pytest.raises(KeyError):
            em.get_budget("nonexistent")

    def test_consume_missing_service_raises(self):
        em = EnergyManager()
        with pytest.raises(KeyError):
            em.consume("nonexistent", 1.0, "brain")

    def test_consume_negative_amount_raises(self):
        em = EnergyManager()
        em.set_budget("svc", 100.0)
        with pytest.raises(ValueError, match="non-negative"):
            em.consume("svc", -5.0, "brain")

    def test_consume_invalid_layer_raises(self):
        em = EnergyManager()
        em.set_budget("svc", 100.0)
        with pytest.raises(ValueError, match="Invalid layer"):
            em.consume("svc", 5.0, "invalid_layer")

    def test_can_afford_true(self):
        em = EnergyManager()
        em.set_budget("svc", 100.0)
        assert em.can_afford("svc", 50.0) is True

    def test_can_afford_false(self):
        em = EnergyManager()
        em.set_budget("svc", 10.0)
        assert em.can_afford("svc", 20.0) is False

    def test_check_and_consume_affordable(self):
        em = EnergyManager()
        em.set_budget("svc", 100.0)
        result = em.check_and_consume("svc", 10.0, "brain")
        assert result is not None
        assert math.isclose(result.consumed, 10.0)

    def test_check_and_consume_not_affordable(self):
        em = EnergyManager()
        em.set_budget("svc", 5.0)
        result = em.check_and_consume("svc", 10.0, "brain")
        assert result is None

    def test_estimate_request_known_type(self):
        em = EnergyManager()
        result = em.estimate_request({"type": "llm_call", "count": 5})
        assert result["estimated_cost"] == pytest.approx(0.05)
        assert result["breakdown"]["per_operation_cost"] == pytest.approx(0.01)
        assert result["breakdown"]["operation_count"] == 5

    def test_estimate_request_unknown_type(self):
        em = EnergyManager()
        result = em.estimate_request({"type": "unknown_op"})
        # Falls back to default 0.05
        assert result["estimated_cost"] == pytest.approx(0.05)

    def test_get_status(self):
        em = EnergyManager()
        em.set_budget("svc", 100.0, warning_threshold_percent=30.0)
        em.consume("svc", 10.0, "brain")
        em.consume("svc", 5.0, "body")

        status = em.get_status("svc")
        assert status["allocated"] == 100.0
        assert math.isclose(status["consumed"], 15.0)
        assert math.isclose(status["remaining"], 85.0)
        assert math.isclose(status["breakdown"]["brain"], 10.0)
        assert math.isclose(status["breakdown"]["body"], 5.0)
        assert math.isclose(status["breakdown"]["nervous"], 0.0)
        assert status["low_energy"] is False

    def test_get_budget_returns_copy(self):
        """Modifying the returned budget should not affect the internal state."""
        em = EnergyManager()
        em.set_budget("svc", 100.0)
        budget = em.get_budget("svc")
        budget.consumed = 999.0
        # Internal state should be unchanged
        assert em.get_budget("svc").consumed == 0.0

    def test_multiple_services_independent(self):
        """Budgets for different services are independent."""
        em = EnergyManager()
        em.set_budget("svc-a", 100.0)
        em.set_budget("svc-b", 200.0)
        em.consume("svc-a", 10.0, "brain")

        assert math.isclose(em.get_budget("svc-a").consumed, 10.0)
        assert math.isclose(em.get_budget("svc-b").consumed, 0.0)
