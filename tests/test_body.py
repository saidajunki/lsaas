"""Property-based tests and unit tests for the Body Manager.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5**

Property 4: 構造変更の記録完全性
  For any applied structural change, the Evolution History entry contains
  before/after snapshots and metadata (reason, trigger metrics, timestamp).
"""

from __future__ import annotations

import asyncio
import json

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from src.body.manager import BodyManager
from src.models import EvolutionEntry, StructuralState


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run_async(coro):
    """Run an async coroutine synchronously (Python 3.7 compatible)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def make_proposal(
    service_name="test-service",
    change_type="scaleChange",
    evolution_level=1,
    field="spec.replicas",
    current_value="3",
    proposed_value="5",
    description="Test change",
    energy_cost=0.05,
    trigger=None,
):
    """Build a minimal proposal dict."""
    return {
        "living_service_name": service_name,
        "change_type": change_type,
        "evolution_level": evolution_level,
        "description": description,
        "estimated_energy_cost": energy_cost,
        "changes": [
            {
                "resource_kind": "Deployment",
                "field": field,
                "current_value": current_value,
                "proposed_value": proposed_value,
            }
        ],
        "trigger": trigger or {"type": "metric", "detail": "cpu 82%"},
    }


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

safe_text = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="-_"),
    min_size=1,
    max_size=20,
)

change_types = st.sampled_from([
    "scaleChange", "cacheAdjustment", "retryOptimization",
    "concurrencyAdjustment", "dependencyUpdate", "schemaChange",
])

evolution_levels = st.sampled_from([1, 2, 3])

non_negative_float = st.floats(
    min_value=0.0, max_value=1e4, allow_nan=False, allow_infinity=False,
)

field_names = st.sampled_from([
    "spec.replicas", "spec.template.spec.containers",
    "cache.maxSize", "retry.maxAttempts", "concurrency.maxWorkers",
])

proposed_values = st.sampled_from(["1", "2", "3", "5", "10", "reduced", "increased"])


@st.composite
def valid_proposals(draw):
    """Generate a valid proposal dict for property testing."""
    service_name = draw(safe_text)
    change_type = draw(change_types)
    level = draw(evolution_levels)
    field = draw(field_names)
    value = draw(proposed_values)
    cost = draw(non_negative_float)
    description = draw(safe_text)

    return {
        "living_service_name": service_name,
        "change_type": change_type,
        "evolution_level": level,
        "description": description,
        "estimated_energy_cost": cost,
        "changes": [
            {
                "resource_kind": "Deployment",
                "field": field,
                "current_value": "auto",
                "proposed_value": value,
            }
        ],
        "trigger": {"type": "metric", "detail": "threshold exceeded"},
    }


# ---------------------------------------------------------------------------
# Property 4: 構造変更の記録完全性
# **Validates: Requirements 3.2, 3.3**
# ---------------------------------------------------------------------------

class TestStructuralChangeRecordCompleteness:
    """Property 4: 構造変更の記録完全性

    For any applied structural change, the Evolution History entry contains
    before/after snapshots and metadata (reason, trigger metrics, timestamp).
    """

    @given(proposal=valid_proposals())
    @settings(max_examples=100)
    def test_successful_change_records_before_after_and_metadata(self, proposal):
        """Every successful change must record before/after snapshots and metadata."""
        manager = BodyManager(use_local_fallback=True)
        service_name = proposal["living_service_name"]

        # Seed initial state
        manager.set_initial_state(service_name, {"spec": {"replicas": 3}})

        result = run_async(manager.apply_change(proposal))

        assert result["success"] is True

        entry = result["entry"]

        # Must have before and after snapshots (as dicts with resources/metadata/timestamp)
        assert "before_snapshot" in entry
        assert "after_snapshot" in entry
        before = entry["before_snapshot"]
        after = entry["after_snapshot"]
        assert "resources" in before
        assert "metadata" in before
        assert "timestamp" in before
        assert "resources" in after
        assert "metadata" in after
        assert "timestamp" in after

        # Must have metadata: change_type, trigger, timestamp, energy_cost
        assert "change_type" in entry
        assert entry["change_type"] == proposal["change_type"]
        assert "trigger" in entry
        assert "timestamp" in entry
        assert len(entry["timestamp"]) > 0
        assert "energy_cost" in entry
        assert entry["energy_cost"] == proposal["estimated_energy_cost"]

        # Must have a unique ID
        assert "id" in entry
        assert entry["id"].startswith("ev-")

        # History must contain the entry
        history = manager.get_history(service_name)
        assert len(history) == 1
        assert history[0].id == entry["id"]

    @given(proposal=valid_proposals())
    @settings(max_examples=100)
    def test_failed_change_also_records_history(self, proposal):
        """Even failed changes must be recorded with before/after snapshots."""
        manager = BodyManager(use_local_fallback=True)
        service_name = proposal["living_service_name"]

        manager.set_initial_state(service_name, {"spec": {"replicas": 3}})

        # Force failure by using a simulated failure value
        proposal["changes"] = [{
            "resource_kind": "Deployment",
            "field": "spec.replicas",
            "current_value": "3",
            "proposed_value": "__SIMULATE_FAILURE__",
        }]

        result = run_async(manager.apply_change(proposal))

        assert result["success"] is False
        assert "error" in result

        entry = result["entry"]
        assert entry["result"] == "failed"
        assert "before_snapshot" in entry
        assert "after_snapshot" in entry
        assert "timestamp" in entry
        assert "trigger" in entry


# ---------------------------------------------------------------------------
# Unit tests: Body Manager
# ---------------------------------------------------------------------------

class TestBodyManagerUnit:
    """Unit tests for BodyManager core functionality."""

    def test_apply_change_success(self):
        """Successful change updates resources and records history."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"spec": {"replicas": 3}})

        proposal = make_proposal(service_name="svc")
        result = run_async(manager.apply_change(proposal))

        assert result["success"] is True
        entry = result["entry"]
        assert entry["result"] == "success"
        assert entry["change_type"] == "scaleChange"

        # Resource should be updated
        state = run_async(manager.snapshot("svc"))
        assert state.resources["spec"]["replicas"] == "5"

    def test_apply_change_rollback_on_failure(self):
        """Failed change rolls back to the before-snapshot state."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"spec": {"replicas": 3}})

        proposal = make_proposal(
            service_name="svc",
            proposed_value="__SIMULATE_FAILURE__",
        )
        result = run_async(manager.apply_change(proposal))

        assert result["success"] is False
        assert "error" in result

        # Resource should be rolled back to original
        state = run_async(manager.snapshot("svc"))
        assert state.resources["spec"]["replicas"] == 3

    def test_apply_change_reports_failure_to_nervous(self):
        """On failure, the on_failure callback is invoked."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"spec": {"replicas": 3}})

        failures = []
        manager.on_failure(lambda name, detail: failures.append((name, detail)))

        proposal = make_proposal(
            service_name="svc",
            proposed_value="__SIMULATE_FAILURE__",
        )
        run_async(manager.apply_change(proposal))

        assert len(failures) == 1
        assert failures[0][0] == "svc"

    def test_snapshot_returns_structural_state(self):
        """snapshot() returns a StructuralState with resources, metadata, timestamp."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"spec": {"replicas": 3}}, {"version": "1"})

        state = run_async(manager.snapshot("svc"))

        assert isinstance(state, StructuralState)
        assert state.resources == {"spec": {"replicas": 3}}
        assert state.metadata == {"version": "1"}
        assert len(state.timestamp) > 0

    def test_snapshot_empty_service(self):
        """snapshot() for unknown service returns empty state."""
        manager = BodyManager(use_local_fallback=True)
        state = run_async(manager.snapshot("nonexistent"))

        assert state.resources == {}
        assert state.metadata == {}

    def test_get_structural_memory(self):
        """get_structural_memory() returns resources, metadata, and recent history."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"spec": {"replicas": 3}})

        # Apply a change to have history
        proposal = make_proposal(service_name="svc")
        run_async(manager.apply_change(proposal))

        memory = run_async(manager.get_structural_memory("svc"))

        assert "resources" in memory
        assert "metadata" in memory
        assert memory["history_count"] == 1
        assert len(memory["recent_changes"]) == 1

    def test_structural_state_json_roundtrip(self):
        """StructuralState serializes and deserializes correctly (Req 3.5)."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"spec": {"replicas": 3}}, {"v": "1"})

        state = run_async(manager.snapshot("svc"))
        json_str = state.to_json()
        restored = StructuralState.from_json(json_str)

        assert restored.resources == state.resources
        assert restored.metadata == state.metadata
        assert restored.timestamp == state.timestamp

    def test_multiple_changes_accumulate_history(self):
        """Multiple changes accumulate in the evolution history."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"spec": {"replicas": 3}})

        for i in range(3):
            proposal = make_proposal(
                service_name="svc",
                proposed_value=str(i + 5),
            )
            run_async(manager.apply_change(proposal))

        history = manager.get_history("svc")
        assert len(history) == 3
        for entry in history:
            assert entry.result == "success"

    def test_nested_field_update(self):
        """Changes to deeply nested fields work correctly."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {})

        proposal = make_proposal(
            service_name="svc",
            field="spec.template.spec.containers",
            proposed_value="updated",
        )
        run_async(manager.apply_change(proposal))

        state = run_async(manager.snapshot("svc"))
        assert state.resources["spec"]["template"]["spec"]["containers"] == "updated"

    def test_history_entries_have_unique_ids(self):
        """Each history entry has a unique ID."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"spec": {"replicas": 3}})

        for i in range(5):
            proposal = make_proposal(
                service_name="svc",
                proposed_value=str(i + 5),
            )
            run_async(manager.apply_change(proposal))

        history = manager.get_history("svc")
        ids = [e.id for e in history]
        assert len(set(ids)) == 5  # all unique

    def test_set_initial_state_and_overwrite(self):
        """set_initial_state can overwrite existing state."""
        manager = BodyManager(use_local_fallback=True)
        manager.set_initial_state("svc", {"a": 1})
        manager.set_initial_state("svc", {"b": 2})

        state = run_async(manager.snapshot("svc"))
        assert state.resources == {"b": 2}
