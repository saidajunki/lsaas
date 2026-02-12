"""Tests for Immune System differentiation plan evaluation.

Tests the evaluate_differentiation_plan() method which checks:
- Resource limits validity (CPU/memory bounds)
- Namespace constraints
- Container image allowlist
- Port range constraints
- Cost envelope check

Requirements: 5.1, 5.2, 5.3, 5.4
"""

from __future__ import annotations

import asyncio

import pytest

from src.immune.engine import ImmuneSystem
from src.differentiation.plan import DifferentiationPlan


def _run(coro):
    """Run an async coroutine synchronously (Python 3.7 compatible)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture
def immune():
    return ImmuneSystem(use_local_fallback=True)


@pytest.fixture
def valid_plan():
    return DifferentiationPlan(
        purpose="ユーザー認証API",
        container_image="python:3.11-slim",
        container_port=8080,
        environment_variables={"APP_ENV": "production"},
        endpoints=[{"path": "/api/auth", "method": "POST"}],
        resource_overrides=None,
        config_data={},
        estimated_energy_cost=0.5,
        rationale={"reasoning": "認証サービスの分化"},
    )


@pytest.fixture
def energy_budget():
    return {"current_consumed": 10.0, "total_budget": 100.0}


# -----------------------------------------------------------------------
# Valid plan tests
# -----------------------------------------------------------------------


def test_valid_plan_is_allowed(immune, valid_plan, energy_budget):
    decision = _run(immune.evaluate_differentiation_plan(
        valid_plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is True
    assert len(decision.violations) == 0


def test_valid_plan_lsaas_apps_namespace(immune, valid_plan, energy_budget):
    decision = _run(immune.evaluate_differentiation_plan(
        valid_plan, energy_budget, namespace="lsaas-apps"
    ))
    assert decision.allowed is True


# -----------------------------------------------------------------------
# Namespace constraint tests
# -----------------------------------------------------------------------


def test_disallowed_namespace_rejected(immune, valid_plan, energy_budget):
    decision = _run(immune.evaluate_differentiation_plan(
        valid_plan, energy_budget, namespace="kube-system"
    ))
    assert decision.allowed is False
    assert any("Namespace" in v.reason for v in decision.violations)


def test_custom_allowed_namespaces(immune, valid_plan, energy_budget):
    decision = _run(immune.evaluate_differentiation_plan(
        valid_plan, energy_budget,
        namespace="custom-ns",
        allowed_namespaces={"custom-ns", "default"},
    ))
    assert decision.allowed is True


# -----------------------------------------------------------------------
# Container image allowlist tests
# -----------------------------------------------------------------------


def test_disallowed_image_rejected(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="evil-registry.io/malware:latest",
        container_port=8080,
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is False
    assert any("image" in v.reason.lower() for v in decision.violations)


def test_allowed_image_prefixes(immune, energy_budget):
    for image in [
        "docker.io/library/python:3.11",
        "ghcr.io/org/app:v1",
        "localhost:5000/myapp:latest",
        "lsaas-auth:v1",
        "nginx:latest",
        "node:18-slim",
    ]:
        plan = DifferentiationPlan(
            purpose="test",
            container_image=image,
            container_port=8080,
            estimated_energy_cost=0.1,
        )
        decision = _run(immune.evaluate_differentiation_plan(
            plan, energy_budget, namespace="default"
        ))
        assert decision.allowed is True, "Image '{}' should be allowed".format(image)


# -----------------------------------------------------------------------
# Port range tests
# -----------------------------------------------------------------------


def test_port_below_minimum_rejected(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=80,
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is False
    assert any("port" in v.reason.lower() for v in decision.violations)


def test_port_above_maximum_rejected(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=70000,
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is False
    assert any("port" in v.reason.lower() for v in decision.violations)


def test_valid_port_range(immune, energy_budget):
    for port in [1024, 3000, 8080, 8443, 65535]:
        plan = DifferentiationPlan(
            purpose="test",
            container_image="python:3.11-slim",
            container_port=port,
            estimated_energy_cost=0.1,
        )
        decision = _run(immune.evaluate_differentiation_plan(
            plan, energy_budget, namespace="default"
        ))
        assert decision.allowed is True, "Port {} should be allowed".format(port)


# -----------------------------------------------------------------------
# Cost envelope tests
# -----------------------------------------------------------------------


def test_cost_envelope_exceeded_rejected(immune):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=8080,
        estimated_energy_cost=50.0,
    )
    budget = {"current_consumed": 60.0, "total_budget": 100.0}
    decision = _run(immune.evaluate_differentiation_plan(
        plan, budget, namespace="default"
    ))
    assert decision.allowed is False
    assert any("cost" in v.reason.lower() or "Cost" in v.reason for v in decision.violations)


def test_cost_envelope_exact_boundary_allowed(immune):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=8080,
        estimated_energy_cost=40.0,
    )
    budget = {"current_consumed": 60.0, "total_budget": 100.0}
    decision = _run(immune.evaluate_differentiation_plan(
        plan, budget, namespace="default"
    ))
    assert decision.allowed is True


# -----------------------------------------------------------------------
# Resource limits tests
# -----------------------------------------------------------------------


def test_cpu_request_below_minimum_rejected(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=8080,
        resource_overrides={"cpu_request": "10m", "cpu_limit": "500m",
                           "memory_request": "128Mi", "memory_limit": "512Mi"},
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is False
    assert any("CPU request" in v.reason for v in decision.violations)


def test_cpu_limit_above_maximum_rejected(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=8080,
        resource_overrides={"cpu_request": "100m", "cpu_limit": "8000m",
                           "memory_request": "128Mi", "memory_limit": "512Mi"},
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is False
    assert any("CPU limit" in v.reason for v in decision.violations)


def test_memory_request_below_minimum_rejected(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=8080,
        resource_overrides={"cpu_request": "100m", "cpu_limit": "500m",
                           "memory_request": "16Mi", "memory_limit": "512Mi"},
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is False
    assert any("Memory request" in v.reason for v in decision.violations)


def test_memory_limit_above_maximum_rejected(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=8080,
        resource_overrides={"cpu_request": "100m", "cpu_limit": "500m",
                           "memory_request": "128Mi", "memory_limit": "8192Mi"},
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is False
    assert any("Memory limit" in v.reason for v in decision.violations)


# -----------------------------------------------------------------------
# Structured violation detail tests (Requirement 5.4)
# -----------------------------------------------------------------------


def test_violation_has_structured_details(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="evil-registry.io/bad:latest",
        container_port=80,
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="kube-system"
    ))
    assert decision.allowed is False
    assert len(decision.violations) >= 3  # image + port + namespace
    for v in decision.violations:
        assert v.policy_name != ""
        assert v.reason != ""


def test_multiple_violations_all_reported(immune):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="evil:latest",
        container_port=80,
        resource_overrides={"cpu_request": "10m", "memory_limit": "9999Mi"},
        estimated_energy_cost=200.0,
    )
    budget = {"current_consumed": 50.0, "total_budget": 100.0}
    decision = _run(immune.evaluate_differentiation_plan(
        plan, budget, namespace="forbidden-ns"
    ))
    assert decision.allowed is False
    # image, port, namespace, cpu_request, memory_limit, cost
    assert len(decision.violations) >= 5


# -----------------------------------------------------------------------
# Dict input and edge cases
# -----------------------------------------------------------------------


def test_dict_input_works(immune, energy_budget):
    plan_dict = {
        "container_image": "python:3.11-slim",
        "container_port": 8080,
        "estimated_energy_cost": 0.1,
        "resource_overrides": None,
    }
    decision = _run(immune.evaluate_differentiation_plan(
        plan_dict, energy_budget, namespace="default"
    ))
    assert decision.allowed is True


def test_no_resource_overrides_passes(immune, energy_budget):
    plan = DifferentiationPlan(
        purpose="test",
        container_image="python:3.11-slim",
        container_port=8080,
        resource_overrides=None,
        estimated_energy_cost=0.1,
    )
    decision = _run(immune.evaluate_differentiation_plan(
        plan, energy_budget, namespace="default"
    ))
    assert decision.allowed is True
