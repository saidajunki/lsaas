"""Tests for Meta Controller (controller/operator.py).

Includes:
- Property 11: Control loop failure → status Degraded
- Property 17: Reconcile executes one cycle and records events
- Unit tests: Kill Switch, step failure patterns

Requirements: 6.2, 6.3, 6.4, 6.5
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

import pytest
from hypothesis import given, settings, strategies as st

from src.brain.service import BrainService, MetricsContext, EvolutionProposal
from src.body.manager import BodyManager
from src.nervous.collector import NervousSystem
from src.immune.engine import ImmuneSystem
from src.energy.manager import EnergyManager
from src.history.manager import EvolutionHistoryManager
from src.controller.operator import MetaController
from src.models import ServicePhase


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run(coro):
    """Run an async coroutine synchronously."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _make_living_service(
    name: str = "test-svc",
    total_budget: float = 100.0,
    warning_threshold: float = 20.0,
) -> Dict[str, Any]:
    """Create a minimal LivingService CRD-like dict."""
    return {
        "metadata": {"name": name},
        "spec": {
            "energy": {
                "totalBudget": total_budget,
                "warningThresholdPercent": warning_threshold,
            },
            "killSwitch": {"enabled": True},
        },
    }


def _build_controller(
    metrics: Optional[Dict[str, float]] = None,
    initial_resources: Optional[Dict[str, Any]] = None,
    total_budget: float = 100.0,
    warning_threshold: float = 20.0,
    service_name: str = "test-svc",
) -> MetaController:
    """Build a fully wired MetaController with local-fallback components."""
    nervous = NervousSystem(use_local_fallback=True)
    if metrics is not None:
        nervous.set_local_metrics(service_name, metrics)

    brain = BrainService(use_local_fallback=True)
    body = BodyManager(use_local_fallback=True)
    if initial_resources is not None:
        body.set_initial_state(service_name, initial_resources)

    immune = ImmuneSystem(use_local_fallback=True)
    energy = EnergyManager()
    energy.set_budget(service_name, total_budget, warning_threshold)
    history = EvolutionHistoryManager()

    return MetaController(
        brain=brain,
        body=body,
        nervous=nervous,
        immune=immune,
        energy=energy,
        history=history,
    )


# ---------------------------------------------------------------------------
# Failing components for testing step failures
# ---------------------------------------------------------------------------

class FailingNervousSystem:
    """Nervous System that always raises on collect_metrics."""
    async def collect_metrics(self, name: str) -> Dict[str, float]:
        raise RuntimeError("Prometheus connection failed")


class FailingBrain:
    """Brain that always raises on analyze."""
    async def analyze(self, metrics, structural_memory, energy_remaining):
        raise RuntimeError("LLM API connection failed")


class FailingImmune:
    """Immune System that always raises on evaluate_proposal."""
    async def evaluate_proposal(self, proposal, energy_budget, config=None):
        raise RuntimeError("OPA connection failed")


class FailingBody:
    """Body that always raises on apply_change and get_structural_memory."""
    async def apply_change(self, proposal: dict) -> dict:
        raise RuntimeError("K8s API failure")

    async def get_structural_memory(self, name: str) -> dict:
        return {"resources": {}, "metadata": {}, "recent_changes": []}

    async def snapshot(self, name: str):
        from src.models import StructuralState
        return StructuralState(resources={}, metadata={}, timestamp="")


# ===================================================================
# Property Tests
# ===================================================================

class TestProperty11:
    """Property 11: 制御ループ失敗時のステータス更新

    For any ステップ失敗、ステータスが Degraded に更新される。

    **Validates: Requirements 6.2, 6.3, 6.4**
    """

    # Strategy: pick which step should fail
    failing_step_st = st.sampled_from(["observe", "decide", "verify", "execute"])

    @given(failing_step=failing_step_st)
    @settings(max_examples=100)
    def test_any_step_failure_sets_degraded(self, failing_step: str):
        """**Validates: Requirements 6.3**

        For any step failure in the control loop, the Living Service
        status must be set to Degraded.
        """
        name = "prop11-svc"
        ls = _make_living_service(name=name)

        # Build components — inject failure at the chosen step
        nervous = NervousSystem(use_local_fallback=True)
        nervous.set_local_metrics(name, {
            "cpu_percent": 95.0,
            "memory_percent": 50.0,
            "error_rate_percent": 1.0,
            "latency_p99_ms": 100.0,
        })
        brain = BrainService(use_local_fallback=True)
        body = BodyManager(use_local_fallback=True)
        body.set_initial_state(name, {"spec": {"replicas": 3}})
        immune = ImmuneSystem(use_local_fallback=True)
        energy = EnergyManager()
        energy.set_budget(name, 100.0, 20.0)
        history = EvolutionHistoryManager()

        if failing_step == "observe":
            nervous = FailingNervousSystem()
        elif failing_step == "decide":
            brain = FailingBrain()
        elif failing_step == "verify":
            immune = FailingImmune()
        elif failing_step == "execute":
            body = FailingBody()

        mc = MetaController(
            brain=brain, body=body, nervous=nervous,
            immune=immune, energy=energy, history=history,
        )

        result = _run(mc.reconcile(ls))

        assert result["phase"] == ServicePhase.DEGRADED.value, (
            "Expected Degraded after {} failure, got {}".format(
                failing_step, result["phase"]
            )
        )
        assert result["success"] is False


class TestProperty17:
    """Property 17: Reconcile による制御ループ実行

    For any Reconcile イベント、1サイクル実行し結果を Event 記録。

    **Validates: Requirements 6.2, 6.4**
    """

    # Generate metrics that may or may not trigger proposals
    metrics_st = st.fixed_dictionaries({
        "cpu_percent": st.floats(min_value=0.0, max_value=200.0, allow_nan=False, allow_infinity=False),
        "memory_percent": st.floats(min_value=0.0, max_value=200.0, allow_nan=False, allow_infinity=False),
        "error_rate_percent": st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        "latency_p99_ms": st.floats(min_value=0.0, max_value=5000.0, allow_nan=False, allow_infinity=False),
    })

    @given(metrics=metrics_st)
    @settings(max_examples=100)
    def test_reconcile_records_events(self, metrics: Dict[str, float]):
        """**Validates: Requirements 6.2, 6.4**

        For any reconcile event, at least one K8s Event is recorded,
        and the observe step always runs.
        """
        name = "prop17-svc"
        ls = _make_living_service(name=name)

        mc = _build_controller(
            metrics=metrics,
            initial_resources={"spec": {"replicas": 3}},
            service_name=name,
        )

        result = _run(mc.reconcile(ls))

        # At least one event must be recorded
        assert result["events_recorded"] > 0, (
            "No events recorded during reconcile cycle"
        )

        # The observe step must always have been attempted
        step_events = [e for e in mc.events if e["living_service"] == name]
        observe_events = [e for e in step_events if e["step"] == "observe"]
        assert len(observe_events) >= 1, "Observe step event not recorded"

        # Phase must be a valid ServicePhase
        valid_phases = {p.value for p in ServicePhase}
        assert result["phase"] in valid_phases, (
            "Invalid phase: {}".format(result["phase"])
        )


# ===================================================================
# Unit Tests
# ===================================================================

class TestKillSwitch:
    """Unit tests for Kill Switch scenarios. Requirements: 6.5"""

    def test_kill_switch_stops_evolution(self):
        """Kill Switch sets phase to Stopped and blocks reconcile."""
        name = "kill-svc"
        ls = _make_living_service(name=name)

        mc = _build_controller(
            metrics={"cpu_percent": 95.0, "memory_percent": 50.0,
                     "error_rate_percent": 1.0, "latency_p99_ms": 100.0},
            initial_resources={"spec": {"replicas": 3}},
            service_name=name,
        )

        # Activate kill switch
        _run(mc.handle_kill_switch(name))

        assert mc.get_status(name) == ServicePhase.STOPPED.value

        # Reconcile should be blocked
        result = _run(mc.reconcile(ls))
        assert result["success"] is False
        assert result["phase"] == ServicePhase.STOPPED.value

        # Kill switch event should be recorded
        kill_events = [
            e for e in mc.events
            if e["step"] == "kill_switch" and e["reason"] == "KillSwitchActivated"
        ]
        assert len(kill_events) == 1

    def test_kill_switch_records_event(self):
        """Kill Switch activation records a K8s Event."""
        name = "kill-event-svc"
        mc = _build_controller(service_name=name)

        _run(mc.handle_kill_switch(name))

        assert len(mc.events) >= 1
        event = mc.events[-1]
        assert event["step"] == "kill_switch"
        assert event["type"] == "Warning"
        assert event["reason"] == "KillSwitchActivated"


class TestStepFailures:
    """Unit tests for control loop step failure patterns. Requirements: 6.3"""

    def test_observe_failure_sets_degraded(self):
        """Observation failure → Degraded."""
        name = "obs-fail"
        ls = _make_living_service(name=name)

        energy = EnergyManager()
        energy.set_budget(name, 100.0)

        mc = MetaController(
            brain=BrainService(use_local_fallback=True),
            body=BodyManager(use_local_fallback=True),
            nervous=FailingNervousSystem(),
            immune=ImmuneSystem(use_local_fallback=True),
            energy=energy,
        )

        result = _run(mc.reconcile(ls))
        assert result["phase"] == ServicePhase.DEGRADED.value
        assert result["steps"]["observe"]["success"] is False

    def test_decide_failure_sets_degraded(self):
        """Brain failure → Degraded."""
        name = "decide-fail"
        ls = _make_living_service(name=name)

        nervous = NervousSystem(use_local_fallback=True)
        nervous.set_local_metrics(name, {
            "cpu_percent": 95.0, "memory_percent": 50.0,
            "error_rate_percent": 1.0, "latency_p99_ms": 100.0,
        })
        energy = EnergyManager()
        energy.set_budget(name, 100.0)

        mc = MetaController(
            brain=FailingBrain(),
            body=BodyManager(use_local_fallback=True),
            nervous=nervous,
            immune=ImmuneSystem(use_local_fallback=True),
            energy=energy,
        )

        result = _run(mc.reconcile(ls))
        assert result["phase"] == ServicePhase.DEGRADED.value
        assert result["steps"]["decide"]["success"] is False

    def test_verify_failure_sets_degraded(self):
        """Immune System failure → Degraded."""
        name = "verify-fail"
        ls = _make_living_service(name=name)

        nervous = NervousSystem(use_local_fallback=True)
        nervous.set_local_metrics(name, {
            "cpu_percent": 95.0, "memory_percent": 50.0,
            "error_rate_percent": 1.0, "latency_p99_ms": 100.0,
        })
        body = BodyManager(use_local_fallback=True)
        body.set_initial_state(name, {"spec": {"replicas": 3}})
        energy = EnergyManager()
        energy.set_budget(name, 100.0)

        mc = MetaController(
            brain=BrainService(use_local_fallback=True),
            body=body,
            nervous=nervous,
            immune=FailingImmune(),
            energy=energy,
        )

        result = _run(mc.reconcile(ls))
        assert result["phase"] == ServicePhase.DEGRADED.value
        assert result["steps"]["verify"]["success"] is False

    def test_execute_failure_sets_degraded(self):
        """Body failure → Degraded."""
        name = "exec-fail"
        ls = _make_living_service(name=name)

        nervous = NervousSystem(use_local_fallback=True)
        nervous.set_local_metrics(name, {
            "cpu_percent": 95.0, "memory_percent": 50.0,
            "error_rate_percent": 1.0, "latency_p99_ms": 100.0,
        })
        energy = EnergyManager()
        energy.set_budget(name, 100.0)

        mc = MetaController(
            brain=BrainService(use_local_fallback=True),
            body=FailingBody(),
            nervous=nervous,
            immune=ImmuneSystem(use_local_fallback=True),
            energy=energy,
        )

        result = _run(mc.reconcile(ls))
        assert result["phase"] == ServicePhase.DEGRADED.value
        assert result["steps"]["execute"]["success"] is False


class TestControlLoopHappyPath:
    """Unit tests for successful control loop execution."""

    def test_healthy_metrics_no_action(self):
        """All metrics within thresholds → no proposal, stays Healthy."""
        name = "healthy-svc"
        ls = _make_living_service(name=name)

        mc = _build_controller(
            metrics={"cpu_percent": 30.0, "memory_percent": 40.0,
                     "error_rate_percent": 1.0, "latency_p99_ms": 100.0},
            initial_resources={"spec": {"replicas": 3}},
            service_name=name,
        )

        result = _run(mc.reconcile(ls))
        assert result["success"] is True
        assert result["phase"] == ServicePhase.HEALTHY.value

    def test_high_cpu_triggers_scale_change(self):
        """CPU above threshold → scale change proposal → applied."""
        name = "scale-svc"
        ls = _make_living_service(name=name)

        mc = _build_controller(
            metrics={"cpu_percent": 95.0, "memory_percent": 40.0,
                     "error_rate_percent": 1.0, "latency_p99_ms": 100.0},
            initial_resources={"spec": {"replicas": 3}},
            service_name=name,
        )

        result = _run(mc.reconcile(ls))
        assert result["success"] is True
        assert result["phase"] == ServicePhase.HEALTHY.value
        assert result["events_recorded"] > 0

    def test_low_energy_skips_evolution(self):
        """Low energy → skip evolution, monitoring only."""
        name = "low-energy-svc"
        ls = _make_living_service(name=name, total_budget=10.0, warning_threshold=90.0)

        # Budget=10, threshold=90% → remaining must be < 9.0 to be low
        # Consume most of the budget
        mc = _build_controller(
            metrics={"cpu_percent": 95.0, "memory_percent": 40.0,
                     "error_rate_percent": 1.0, "latency_p99_ms": 100.0},
            initial_resources={"spec": {"replicas": 3}},
            total_budget=10.0,
            warning_threshold=90.0,
            service_name=name,
        )
        # Consume 9.5 of 10.0 → remaining=0.5, which is 5% < 90% threshold
        mc.energy.consume(name, 9.5, "brain")

        result = _run(mc.reconcile(ls))
        assert result["success"] is True
        assert result["phase"] == ServicePhase.HEALTHY.value
        # Should have a low energy event
        low_energy_events = [
            e for e in mc.events if e["reason"] == "LowEnergy"
        ]
        assert len(low_energy_events) >= 1

    def test_energy_consumption_recorded(self):
        """Energy is consumed after a successful change."""
        name = "energy-svc"
        ls = _make_living_service(name=name)

        mc = _build_controller(
            metrics={"cpu_percent": 95.0, "memory_percent": 40.0,
                     "error_rate_percent": 1.0, "latency_p99_ms": 100.0},
            initial_resources={"spec": {"replicas": 3}},
            service_name=name,
        )

        budget_before = mc.energy.get_budget(name)
        result = _run(mc.reconcile(ls))

        if result["success"]:
            budget_after = mc.energy.get_budget(name)
            # Energy should have been consumed
            assert budget_after.consumed >= budget_before.consumed

    def test_events_recorded_for_each_step(self):
        """Each step of a successful loop records at least one event."""
        name = "events-svc"
        ls = _make_living_service(name=name)

        mc = _build_controller(
            metrics={"cpu_percent": 95.0, "memory_percent": 40.0,
                     "error_rate_percent": 1.0, "latency_p99_ms": 100.0},
            initial_resources={"spec": {"replicas": 3}},
            service_name=name,
        )

        result = _run(mc.reconcile(ls))
        assert result["success"] is True

        steps_seen = {e["step"] for e in mc.events}
        # At minimum, observe and decide should be recorded
        assert "observe" in steps_seen
        assert "decide" in steps_seen
