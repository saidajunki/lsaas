"""Tests for Brain Service purpose analysis (differentiation).

Tests analyze_purpose(), _analyze_purpose_locally(), and _generate_fallback_plan().

Requirements: 3.1, 3.2, 3.4, 3.5, 3.6
"""

from __future__ import annotations

import asyncio

import pytest

from src.brain.service import BrainService
from src.differentiation.plan import DifferentiationPlan


def _run(coro):
    """Run an async coroutine synchronously (Python 3.7 compatible)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture
def brain():
    return BrainService(use_local_fallback=True)


# -----------------------------------------------------------------------
# analyze_purpose: structural completeness
# -----------------------------------------------------------------------


def test_analyze_purpose_returns_differentiation_plan(brain):
    plan = _run(brain.analyze_purpose("ユーザー認証APIの提供", 50.0))
    assert isinstance(plan, DifferentiationPlan)


def test_analyze_purpose_has_container_image(brain):
    plan = _run(brain.analyze_purpose("REST API サービス", 50.0))
    assert plan.container_image != ""


def test_analyze_purpose_has_non_negative_energy(brain):
    plan = _run(brain.analyze_purpose("データ分析サービス", 50.0))
    assert plan.estimated_energy_cost >= 0


def test_analyze_purpose_has_non_empty_rationale(brain):
    plan = _run(brain.analyze_purpose("Web フロントエンド", 50.0))
    assert plan.rationale is not None
    assert len(plan.rationale) > 0


def test_analyze_purpose_has_purpose_set(brain):
    purpose = "バッチ処理ワーカー"
    plan = _run(brain.analyze_purpose(purpose, 50.0))
    assert plan.purpose == purpose


# -----------------------------------------------------------------------
# Keyword-based local analysis
# -----------------------------------------------------------------------


def test_auth_purpose_generates_auth_endpoints(brain):
    plan = _run(brain.analyze_purpose("ユーザー認証API", 50.0))
    paths = [ep.get("path", "") for ep in plan.endpoints]
    assert any("auth" in p for p in paths)


def test_api_purpose_generates_crud_endpoints(brain):
    plan = _run(brain.analyze_purpose("REST API サービス", 50.0))
    assert len(plan.endpoints) >= 2


def test_web_purpose_uses_nginx(brain):
    plan = _run(brain.analyze_purpose("Web フロントエンド", 50.0))
    assert "nginx" in plan.container_image


def test_worker_purpose_generates_health_only(brain):
    plan = _run(brain.analyze_purpose("バッチ処理 worker", 50.0))
    paths = [ep.get("path", "") for ep in plan.endpoints]
    assert "/health" in paths


def test_generic_purpose_still_works(brain):
    plan = _run(brain.analyze_purpose("何か特殊なサービス", 50.0))
    assert plan.container_image != ""
    assert plan.estimated_energy_cost >= 0


# -----------------------------------------------------------------------
# Fallback plan
# -----------------------------------------------------------------------


def test_fallback_plan_has_minimal_structure(brain):
    plan = brain._generate_fallback_plan("テスト目的")
    assert plan.container_image == "python:3.11-slim"
    assert plan.container_port == 8080
    assert plan.estimated_energy_cost >= 0
    assert "fallback" in plan.rationale.get("analysis_mode", "")


def test_fallback_plan_has_health_endpoint(brain):
    plan = brain._generate_fallback_plan("テスト目的")
    paths = [ep.get("path", "") for ep in plan.endpoints]
    assert "/health" in paths


# -----------------------------------------------------------------------
# LLM failure falls back gracefully
# -----------------------------------------------------------------------


def test_llm_failure_returns_fallback():
    """When LLM mode fails, should return fallback plan."""
    brain = BrainService(use_local_fallback=False)
    # No LLM client configured, so it will fail and fall back
    plan = _run(brain.analyze_purpose("テスト", 50.0))
    assert isinstance(plan, DifferentiationPlan)
    assert plan.container_image != ""
    assert plan.estimated_energy_cost >= 0
