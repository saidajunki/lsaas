"""Tests for DifferentiationEngine.

Tests the integrated differentiation process:
purpose analysis -> verification -> merge -> resource creation -> health check -> transition.

Requirements: 3.1, 4.1, 5.1, 9.1, 9.4
"""

from __future__ import annotations

import asyncio

import pytest

from src.brain.service import BrainService
from src.body.manager import BodyManager
from src.immune.engine import ImmuneSystem
from src.differentiation.engine import DifferentiationEngine
from src.differentiation.genetic_blueprint import GeneticBlueprint
from src.differentiation.lifecycle import LifecycleManager
from src.models import LifecyclePhase


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture
def engine():
    brain = BrainService(use_local_fallback=True)
    body = BodyManager(use_local_fallback=True)
    immune = ImmuneSystem(use_local_fallback=True)
    blueprint = GeneticBlueprint()
    lifecycle = LifecycleManager()
    return DifferentiationEngine(
        brain=brain,
        body=body,
        immune=immune,
        energy=None,
        genetic_blueprint=blueprint,
        lifecycle=lifecycle,
    )


@pytest.fixture
def living_service():
    return {
        "name": "test-service",
        "purpose": "ユーザー認証APIの提供",
        "namespace": "default",
        "energy_remaining": 50.0,
        "energy_consumed": 5.0,
        "energy_total": 100.0,
    }


# -----------------------------------------------------------------------
# Successful differentiation
# -----------------------------------------------------------------------


def test_differentiate_success(engine, living_service):
    result = _run(engine.differentiate(living_service))
    assert result["success"] is True
    assert "summary" in result
    assert "plan" in result


def test_differentiate_records_events(engine, living_service):
    result = _run(engine.differentiate(living_service))
    events = result["events"]
    assert len(events) >= 5  # started, analyzed, approved, built, created, health, transitions, completed
    event_types = [e["type"] for e in events]
    assert "differentiation_started" in event_types
    assert "purpose_analyzed" in event_types
    assert "differentiation_completed" in event_types


def test_differentiate_summary_has_required_fields(engine, living_service):
    result = _run(engine.differentiate(living_service))
    summary = result["summary"]
    assert "duration_seconds" in summary
    assert "resources_created" in summary
    assert "energy_consumed" in summary
    assert "final_phase" in summary


def test_differentiate_transitions_to_infant(engine, living_service):
    result = _run(engine.differentiate(living_service))
    assert result["success"] is True
    phase = engine.lifecycle.get_phase("test-service")
    assert phase == LifecyclePhase.INFANT


def test_differentiate_creates_resources(engine, living_service):
    result = _run(engine.differentiate(living_service))
    summary = result["summary"]
    assert summary["resources_created"] >= 2  # at least Deployment + Service


# -----------------------------------------------------------------------
# Immune System rejection
# -----------------------------------------------------------------------


def test_differentiate_rejected_by_immune(engine):
    """Plan with disallowed image should be rejected."""
    ls = {
        "name": "bad-service",
        "purpose": "evil service",
        "namespace": "kube-system",  # disallowed namespace
        "energy_remaining": 50.0,
        "energy_consumed": 5.0,
        "energy_total": 100.0,
    }
    result = _run(engine.differentiate(ls))
    assert result["success"] is False
    assert "violations" in result
    event_types = [e["type"] for e in result["events"]]
    assert "plan_rejected" in event_types


# -----------------------------------------------------------------------
# Event recording
# -----------------------------------------------------------------------


def test_get_events_returns_recorded_events(engine, living_service):
    _run(engine.differentiate(living_service))
    events = engine.get_events()
    assert len(events) > 0
    for event in events:
        assert "service" in event
        assert "type" in event
        assert "detail" in event
        assert "timestamp" in event


def test_events_include_failure_details_on_rejection(engine):
    ls = {
        "name": "rejected-svc",
        "purpose": "test",
        "namespace": "forbidden-ns",
        "energy_remaining": 50.0,
        "energy_consumed": 5.0,
        "energy_total": 100.0,
    }
    result = _run(engine.differentiate(ls))
    assert result["success"] is False
    rejected_events = [
        e for e in result["events"] if e["type"] == "plan_rejected"
    ]
    assert len(rejected_events) == 1
    assert "violations" in rejected_events[0]["detail"]


# -----------------------------------------------------------------------
# Cost envelope rejection
# -----------------------------------------------------------------------


def test_differentiate_cost_envelope_rejection(engine):
    ls = {
        "name": "expensive-svc",
        "purpose": "データ分析サービス",
        "namespace": "default",
        "energy_remaining": 0.01,
        "energy_consumed": 99.99,
        "energy_total": 100.0,
    }
    result = _run(engine.differentiate(ls))
    assert result["success"] is False


# -----------------------------------------------------------------------
# Multiple differentiations
# -----------------------------------------------------------------------


def test_multiple_differentiations_independent(engine):
    ls1 = {
        "name": "svc-1",
        "purpose": "認証API",
        "namespace": "default",
        "energy_remaining": 50.0,
        "energy_consumed": 5.0,
        "energy_total": 100.0,
    }
    ls2 = {
        "name": "svc-2",
        "purpose": "Web フロントエンド",
        "namespace": "default",
        "energy_remaining": 50.0,
        "energy_consumed": 5.0,
        "energy_total": 100.0,
    }
    r1 = _run(engine.differentiate(ls1))
    r2 = _run(engine.differentiate(ls2))
    assert r1["success"] is True
    assert r2["success"] is True
    assert engine.lifecycle.get_phase("svc-1") == LifecyclePhase.INFANT
    assert engine.lifecycle.get_phase("svc-2") == LifecyclePhase.INFANT
