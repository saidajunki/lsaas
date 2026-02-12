"""Property-based and unit tests for the Brain Service.

**Validates: Requirements 2.1, 2.3, 2.4, 2.5, 8.3, 8.4, 8.5**

Property 2: Brain 出力の構造的完全性
Property 3: 異常メトリクスからの提案生成
Property 15: エネルギー認識型 Brain 実行
"""

from __future__ import annotations

import asyncio

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from src.brain.service import (
    BrainService,
    MetricsContext,
    EvolutionProposal,
    LEVEL1_CHANGES,
    LEVEL2_CHANGES,
    LEVEL3_CHANGES,
    DEFAULT_THRESHOLDS,
    DEFAULT_LLM_CALL_COST,
)
from src.models import ChangeType, EvolutionLevel


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _brain(**kwargs) -> BrainService:
    """Create a BrainService in local fallback mode."""
    defaults = {"use_local_fallback": True}
    defaults.update(kwargs)
    return BrainService(**defaults)


def _run(coro):
    """Run an async coroutine synchronously (Python 3.7 compatible)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


ALL_CHANGE_TYPES = [ct.value for ct in ChangeType]

# Hypothesis strategies
non_negative_float = st.floats(
    min_value=0.0, max_value=1e6, allow_nan=False, allow_infinity=False
)
positive_float = st.floats(
    min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False
)
any_change_type = st.sampled_from(ALL_CHANGE_TYPES)

# Metrics strategy: values that are within normal range (below thresholds)
normal_metrics = st.builds(
    MetricsContext,
    cpu_percent=st.floats(min_value=0.0, max_value=79.0, allow_nan=False, allow_infinity=False),
    memory_percent=st.floats(min_value=0.0, max_value=84.0, allow_nan=False, allow_infinity=False),
    error_rate_percent=st.floats(min_value=0.0, max_value=4.9, allow_nan=False, allow_infinity=False),
    latency_p99_ms=st.floats(min_value=0.0, max_value=499.0, allow_nan=False, allow_infinity=False),
    evolution_count=st.integers(min_value=0, max_value=100),
    recent_changes=st.just([]),
)

# Metrics strategy: at least one metric exceeds its threshold
def _abnormal_metrics_strategy():
    """Generate metrics where at least one value exceeds its threshold."""
    return st.builds(
        MetricsContext,
        cpu_percent=st.floats(
            min_value=80.1, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        memory_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        error_rate_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        latency_p99_ms=st.floats(
            min_value=0.0, max_value=10000.0, allow_nan=False, allow_infinity=False
        ),
        evolution_count=st.integers(min_value=0, max_value=100),
        recent_changes=st.just([]),
    ) | st.builds(
        MetricsContext,
        cpu_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        memory_percent=st.floats(
            min_value=85.1, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        error_rate_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        latency_p99_ms=st.floats(
            min_value=0.0, max_value=10000.0, allow_nan=False, allow_infinity=False
        ),
        evolution_count=st.integers(min_value=0, max_value=100),
        recent_changes=st.just([]),
    ) | st.builds(
        MetricsContext,
        cpu_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        memory_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        error_rate_percent=st.floats(
            min_value=5.1, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        latency_p99_ms=st.floats(
            min_value=0.0, max_value=10000.0, allow_nan=False, allow_infinity=False
        ),
        evolution_count=st.integers(min_value=0, max_value=100),
        recent_changes=st.just([]),
    ) | st.builds(
        MetricsContext,
        cpu_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        memory_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        error_rate_percent=st.floats(
            min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False
        ),
        latency_p99_ms=st.floats(
            min_value=500.1, max_value=10000.0, allow_nan=False, allow_infinity=False
        ),
        evolution_count=st.integers(min_value=0, max_value=100),
        recent_changes=st.just([]),
    )


abnormal_metrics = _abnormal_metrics_strategy()

# Any metrics (may or may not exceed thresholds)
any_metrics = st.builds(
    MetricsContext,
    cpu_percent=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    memory_percent=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    error_rate_percent=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    latency_p99_ms=st.floats(min_value=0.0, max_value=10000.0, allow_nan=False, allow_infinity=False),
    evolution_count=st.integers(min_value=0, max_value=100),
    recent_changes=st.just([]),
)

structural_memory = st.fixed_dictionaries({
    "replicas": st.integers(min_value=1, max_value=20),
})

ample_energy = st.floats(min_value=10.0, max_value=1000.0, allow_nan=False, allow_infinity=False)


# ---------------------------------------------------------------------------
# Property 2: Brain 出力の構造的完全性
# For any analysis result, the generated Evolution Proposal has a valid
# evolution level (1, 2, 3) and structured rationale.
# **Validates: Requirements 2.3, 2.4**
# ---------------------------------------------------------------------------

class TestProperty2BrainOutputStructuralCompleteness:
    """Property 2: Brain 出力の構造的完全性"""

    @given(
        metrics=abnormal_metrics,
        memory=structural_memory,
        energy=ample_energy,
    )
    @settings(max_examples=100)
    def test_proposal_has_valid_evolution_level(self, metrics, memory, energy):
        """**Validates: Requirements 2.3**

        For any analysis result that produces a proposal, the evolution level
        is one of 1, 2, or 3.
        """
        brain = _brain()
        proposal = _run(brain.analyze(metrics, memory, energy))

        if proposal is not None:
            assert proposal.evolution_level in (1, 2, 3)

    @given(
        metrics=abnormal_metrics,
        memory=structural_memory,
        energy=ample_energy,
    )
    @settings(max_examples=100)
    def test_proposal_has_structured_rationale(self, metrics, memory, energy):
        """**Validates: Requirements 2.4**

        For any analysis result that produces a proposal, the rationale
        contains metrics and reasoning fields.
        """
        brain = _brain()
        proposal = _run(brain.analyze(metrics, memory, energy))

        if proposal is not None:
            assert isinstance(proposal.rationale, dict)
            assert "metrics" in proposal.rationale or "reasoning" in proposal.rationale
            assert "reasoning" in proposal.rationale
            assert isinstance(proposal.rationale["reasoning"], str)
            assert len(proposal.rationale["reasoning"]) > 0

    @given(
        metrics=abnormal_metrics,
        memory=structural_memory,
        energy=ample_energy,
    )
    @settings(max_examples=100)
    def test_proposal_has_required_fields(self, metrics, memory, energy):
        """**Validates: Requirements 2.3, 2.4**

        For any proposal, all required fields are present and well-typed.
        """
        brain = _brain()
        proposal = _run(brain.analyze(metrics, memory, energy))

        if proposal is not None:
            assert isinstance(proposal.evolution_level, int)
            assert isinstance(proposal.change_type, str)
            assert len(proposal.change_type) > 0
            assert isinstance(proposal.description, str)
            assert len(proposal.description) > 0
            assert isinstance(proposal.rationale, dict)
            assert isinstance(proposal.estimated_energy_cost, (int, float))
            assert proposal.estimated_energy_cost >= 0
            assert isinstance(proposal.changes, list)


# ---------------------------------------------------------------------------
# Property 3: 異常メトリクスからの提案生成
# For any metrics where at least one threshold is exceeded, Brain generates
# at least one proposal. When all metrics are within thresholds, Brain
# returns no-op (None).
# **Validates: Requirements 2.1**
# ---------------------------------------------------------------------------

class TestProperty3AbnormalMetricsProposalGeneration:
    """Property 3: 異常メトリクスからの提案生成"""

    @given(
        metrics=abnormal_metrics,
        memory=structural_memory,
        energy=ample_energy,
    )
    @settings(max_examples=100)
    def test_abnormal_metrics_generate_proposal(self, metrics, memory, energy):
        """**Validates: Requirements 2.1**

        For any metrics set where at least one metric exceeds its threshold,
        Brain generates at least one Evolution Proposal.
        """
        brain = _brain()
        proposal = _run(brain.analyze(metrics, memory, energy))

        assert proposal is not None, (
            "Expected a proposal for abnormal metrics but got None. "
            "Metrics: cpu={}, mem={}, err={}, lat={}".format(
                metrics.cpu_percent,
                metrics.memory_percent,
                metrics.error_rate_percent,
                metrics.latency_p99_ms,
            )
        )

    @given(
        metrics=normal_metrics,
        memory=structural_memory,
        energy=ample_energy,
    )
    @settings(max_examples=100)
    def test_normal_metrics_return_noop(self, metrics, memory, energy):
        """**Validates: Requirements 2.1**

        When all metrics are within thresholds, Brain returns no-op (None).
        """
        brain = _brain()
        proposal = _run(brain.analyze(metrics, memory, energy))

        assert proposal is None, (
            "Expected no-op for normal metrics but got a proposal: {}".format(
                proposal
            )
        )


# ---------------------------------------------------------------------------
# Property 15: エネルギー認識型 Brain 実行
# For any request, when energy is insufficient, Brain generates an energy
# addition proposal instead of a regular proposal.
# **Validates: Requirements 8.3, 8.4, 8.5**
# ---------------------------------------------------------------------------

class TestProperty15EnergyAwareBrainExecution:
    """Property 15: エネルギー認識型 Brain 実行"""

    @given(
        metrics=abnormal_metrics,
        memory=structural_memory,
    )
    @settings(max_examples=100)
    def test_insufficient_energy_generates_energy_proposal(self, metrics, memory):
        """**Validates: Requirements 8.3, 8.5**

        When energy remaining is less than the LLM call cost, Brain generates
        an energy addition proposal with required amount, reason, and expected effect.
        """
        brain = _brain()
        # Energy below the LLM call cost
        energy_remaining = brain.llm_call_cost * 0.5

        proposal = _run(brain.analyze(metrics, memory, energy_remaining))

        assert proposal is not None
        assert proposal.change_type == "energyAddition"
        assert proposal.evolution_level == EvolutionLevel.REQUIRE_APPROVAL.value
        # Rationale should explain the energy shortfall
        assert "energy_shortfall" in proposal.rationale or "エネルギー" in proposal.description
        assert proposal.estimated_energy_cost == 0.0  # The proposal itself is free

    @given(
        metrics=abnormal_metrics,
        memory=structural_memory,
        energy=ample_energy,
    )
    @settings(max_examples=100)
    def test_sufficient_energy_does_not_generate_energy_proposal(self, metrics, memory, energy):
        """**Validates: Requirements 8.3**

        When energy is sufficient, Brain generates a regular proposal (not energy addition).
        """
        brain = _brain()
        proposal = _run(brain.analyze(metrics, memory, energy))

        assert proposal is not None
        assert proposal.change_type != "energyAddition"

    @given(
        metrics=any_metrics,
        memory=structural_memory,
    )
    @settings(max_examples=100)
    def test_zero_energy_always_generates_energy_proposal(self, metrics, memory):
        """**Validates: Requirements 8.5**

        With zero energy, Brain always generates an energy addition proposal
        (regardless of metrics).
        """
        brain = _brain()
        proposal = _run(brain.analyze(metrics, memory, 0.0))

        assert proposal is not None
        assert proposal.change_type == "energyAddition"
        assert "エネルギー" in proposal.description


# ---------------------------------------------------------------------------
# Unit tests: LLM failure fallback, energy rejection, classify_evolution_level
# **Validates: Requirements 2.5, 8.3**
# ---------------------------------------------------------------------------

class TestBrainServiceUnitTests:
    """Unit tests for Brain Service edge cases."""

    def test_llm_api_failure_returns_noop(self):
        """**Validates: Requirements 2.5**

        When LLM API connection fails, Brain returns no-op (None).
        """
        # Use a non-fallback brain with an unreachable LLM URL
        brain = BrainService(
            config={
                "llm_url": "http://localhost:99999/v1/chat/completions",
                "api_key": "fake-key",
            },
            use_local_fallback=False,
        )
        metrics = MetricsContext(
            cpu_percent=95.0,
            memory_percent=90.0,
            error_rate_percent=10.0,
            latency_p99_ms=1000.0,
            evolution_count=5,
            recent_changes=[],
        )

        proposal = _run(brain.analyze(metrics, {"replicas": 3}, 100.0))

        # Should return None (no-op) on LLM failure
        assert proposal is None

    def test_energy_insufficient_rejects_execution(self):
        """**Validates: Requirements 8.3**

        When energy is insufficient for the LLM call, Brain returns an
        energy addition proposal instead of performing analysis.
        """
        brain = _brain()
        metrics = MetricsContext(
            cpu_percent=95.0,
            memory_percent=90.0,
            error_rate_percent=10.0,
            latency_p99_ms=1000.0,
            evolution_count=5,
            recent_changes=[],
        )

        # Very low energy
        proposal = _run(brain.analyze(metrics, {"replicas": 3}, 0.001))

        assert proposal is not None
        assert proposal.change_type == "energyAddition"

    def test_classify_evolution_level_level1(self):
        """Level 1 change types are classified correctly."""
        brain = _brain()
        for ct in LEVEL1_CHANGES:
            assert brain.classify_evolution_level(ct) == 1

    def test_classify_evolution_level_level2(self):
        """Level 2 change types are classified correctly."""
        brain = _brain()
        for ct in LEVEL2_CHANGES:
            assert brain.classify_evolution_level(ct) == 2

    def test_classify_evolution_level_level3(self):
        """Level 3 change types are classified correctly."""
        brain = _brain()
        for ct in LEVEL3_CHANGES:
            assert brain.classify_evolution_level(ct) == 3

    def test_classify_unknown_change_type_defaults_to_level3(self):
        """Unknown change types default to Level 3 (safest)."""
        brain = _brain()
        assert brain.classify_evolution_level("unknownChange") == 3

    def test_estimate_energy_returns_cost_breakdown(self):
        """estimate_energy returns a dict with estimated_cost and breakdown."""
        brain = _brain()
        result = _run(brain.estimate_energy("Scale up replicas", {"replicas": 3}))

        assert "estimated_cost" in result
        assert result["estimated_cost"] > 0
        assert "breakdown" in result
        assert "analysis_cost" in result["breakdown"]
        assert "execution_cost" in result["breakdown"]

    def test_estimate_energy_schema_change(self):
        """Schema-related requests get higher cost estimates."""
        brain = _brain()
        result = _run(brain.estimate_energy("Update database schema", {"replicas": 3}))

        assert result["estimated_cost"] > 0.1  # Schema changes are expensive

    def test_analyze_cpu_threshold_exceeded(self):
        """Specific scenario: CPU exceeds threshold → scale change proposal."""
        brain = _brain()
        metrics = MetricsContext(
            cpu_percent=95.0,
            memory_percent=50.0,
            error_rate_percent=1.0,
            latency_p99_ms=200.0,
            evolution_count=3,
            recent_changes=[],
        )

        proposal = _run(brain.analyze(metrics, {"replicas": 3}, 100.0))

        assert proposal is not None
        assert proposal.change_type == ChangeType.SCALE_CHANGE.value
        assert proposal.evolution_level == 1

    def test_analyze_memory_threshold_exceeded(self):
        """Specific scenario: Memory exceeds threshold → cache adjustment."""
        brain = _brain()
        metrics = MetricsContext(
            cpu_percent=50.0,
            memory_percent=95.0,
            error_rate_percent=1.0,
            latency_p99_ms=200.0,
            evolution_count=3,
            recent_changes=[],
        )

        proposal = _run(brain.analyze(metrics, {"replicas": 3}, 100.0))

        assert proposal is not None
        # Memory is the worst violation here
        assert proposal.change_type in (
            ChangeType.CACHE_ADJUSTMENT.value,
            ChangeType.SCALE_CHANGE.value,
        )

    def test_analyze_all_normal_returns_none(self):
        """When all metrics are normal, analyze returns None (no-op)."""
        brain = _brain()
        metrics = MetricsContext(
            cpu_percent=50.0,
            memory_percent=60.0,
            error_rate_percent=1.0,
            latency_p99_ms=200.0,
            evolution_count=3,
            recent_changes=[],
        )

        proposal = _run(brain.analyze(metrics, {"replicas": 3}, 100.0))

        assert proposal is None

    def test_brain_is_volatile_no_persistent_state(self):
        """**Validates: Requirements 2.2**

        Brain does not hold persistent state between calls.
        Two separate analyze calls with the same input produce equivalent results.
        """
        brain = _brain()
        metrics = MetricsContext(
            cpu_percent=95.0,
            memory_percent=50.0,
            error_rate_percent=1.0,
            latency_p99_ms=200.0,
            evolution_count=3,
            recent_changes=[],
        )
        memory = {"replicas": 3}

        proposal1 = _run(brain.analyze(metrics, memory, 100.0))
        proposal2 = _run(brain.analyze(metrics, memory, 100.0))

        # Both calls should produce equivalent proposals
        assert proposal1 is not None
        assert proposal2 is not None
        assert proposal1.change_type == proposal2.change_type
        assert proposal1.evolution_level == proposal2.evolution_level

    def test_proposal_to_dict_roundtrip(self):
        """EvolutionProposal can be serialized and deserialized."""
        proposal = EvolutionProposal(
            evolution_level=1,
            change_type="scaleChange",
            description="Test proposal",
            rationale={"metrics": {}, "reasoning": "test"},
            estimated_energy_cost=0.05,
            changes=[{"field": "replicas", "value": "5"}],
        )

        data = proposal.to_dict()
        restored = EvolutionProposal.from_dict(data)

        assert restored.evolution_level == proposal.evolution_level
        assert restored.change_type == proposal.change_type
        assert restored.description == proposal.description
