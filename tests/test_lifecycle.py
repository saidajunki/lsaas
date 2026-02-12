"""Tests for LifecycleManager."""

from __future__ import annotations

import pytest

from src.models import LifecyclePhase
from src.differentiation.lifecycle import (
    LifecycleManager,
    TransitionResult,
    VALID_TRANSITIONS,
    DEFAULT_STABLE_THRESHOLD,
)
from src.history.manager import EvolutionHistoryManager


class TestLifecycleManagerBasics:
    """基本的なフェーズ管理のテスト。"""

    def test_new_service_starts_at_stem(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        assert lm.get_phase("svc-1") == LifecyclePhase.STEM

    def test_unregistered_service_returns_stem(self):
        lm = LifecycleManager()
        assert lm.get_phase("unknown") == LifecyclePhase.STEM

    def test_register_initializes_stable_count(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        assert lm.get_stable_count("svc-1") == 0


class TestStemToEmbryo:
    """Stem → Embryo 遷移のテスト。"""

    def test_success_with_plan_and_approval(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        result = lm.transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": True,
            "immune_approved": True,
        })
        assert result.success is True
        assert lm.get_phase("svc-1") == LifecyclePhase.EMBRYO

    def test_rejected_without_plan(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        result = lm.transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": False,
            "immune_approved": True,
        })
        assert result.success is False
        assert lm.get_phase("svc-1") == LifecyclePhase.STEM
        assert any("Plan" in c for c in result.unmet_conditions)

    def test_rejected_without_immune_approval(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        result = lm.transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": True,
            "immune_approved": False,
        })
        assert result.success is False
        assert any("Immune" in c for c in result.unmet_conditions)


class TestEmbryoToInfant:
    """Embryo → Infant 遷移のテスト。"""

    def _make_embryo(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        lm.transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": True,
            "immune_approved": True,
        })
        return lm

    def test_success_with_running_infra(self):
        lm = self._make_embryo()
        result = lm.transition("svc-1", LifecyclePhase.INFANT, {
            "infrastructure_running": True,
        })
        assert result.success is True
        assert lm.get_phase("svc-1") == LifecyclePhase.INFANT

    def test_rejected_without_running_infra(self):
        lm = self._make_embryo()
        result = lm.transition("svc-1", LifecyclePhase.INFANT, {
            "infrastructure_running": False,
        })
        assert result.success is False
        assert lm.get_phase("svc-1") == LifecyclePhase.EMBRYO


class TestInfantToAdult:
    """Infant → Adult 遷移のテスト。"""

    def _make_infant(self):
        lm = LifecycleManager(stable_threshold=3)
        lm.register_service("svc-1")
        lm.transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": True,
            "immune_approved": True,
        })
        lm.transition("svc-1", LifecyclePhase.INFANT, {
            "infrastructure_running": True,
        })
        return lm

    def test_success_after_stable_cycles(self):
        lm = self._make_infant()
        for _ in range(3):
            lm.record_stable_cycle("svc-1")
        result = lm.transition("svc-1", LifecyclePhase.ADULT, {
            "service_name": "svc-1",
            "metrics_healthy": True,
        })
        assert result.success is True
        assert lm.get_phase("svc-1") == LifecyclePhase.ADULT

    def test_rejected_insufficient_stable_cycles(self):
        lm = self._make_infant()
        lm.record_stable_cycle("svc-1")
        result = lm.transition("svc-1", LifecyclePhase.ADULT, {
            "service_name": "svc-1",
            "metrics_healthy": True,
        })
        assert result.success is False
        assert any("安定サイクル" in c for c in result.unmet_conditions)

    def test_rejected_unhealthy_metrics(self):
        lm = self._make_infant()
        for _ in range(3):
            lm.record_stable_cycle("svc-1")
        result = lm.transition("svc-1", LifecyclePhase.ADULT, {
            "service_name": "svc-1",
            "metrics_healthy": False,
        })
        assert result.success is False
        assert any("メトリクス" in c for c in result.unmet_conditions)

    def test_reset_stable_count(self):
        lm = self._make_infant()
        lm.record_stable_cycle("svc-1")
        lm.record_stable_cycle("svc-1")
        lm.reset_stable_count("svc-1")
        assert lm.get_stable_count("svc-1") == 0


class TestInvalidTransitions:
    """無効な遷移のテスト。"""

    def test_stem_to_infant_rejected(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        result = lm.transition("svc-1", LifecyclePhase.INFANT, {})
        assert result.success is False

    def test_stem_to_adult_rejected(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        result = lm.transition("svc-1", LifecyclePhase.ADULT, {})
        assert result.success is False

    def test_adult_has_no_transitions(self):
        assert VALID_TRANSITIONS[LifecyclePhase.ADULT] == []


class TestRollbackTransitions:
    """ロールバック遷移のテスト。"""

    def test_embryo_to_stem_rollback(self):
        lm = LifecycleManager()
        lm.register_service("svc-1")
        lm.transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": True,
            "immune_approved": True,
        })
        result = lm.transition("svc-1", LifecyclePhase.STEM, {})
        assert result.success is True
        assert lm.get_phase("svc-1") == LifecyclePhase.STEM


class TestHistoryIntegration:
    """Evolution History との統合テスト。"""

    def test_successful_transition_records_history(self):
        hm = EvolutionHistoryManager()
        lm = LifecycleManager(history_manager=hm)
        lm.register_service("svc-1")
        lm.transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": True,
            "immune_approved": True,
        })
        assert len(hm) == 1
        entry = hm.entries[0]
        assert entry.change_type == "lifecycle_transition"
        assert entry.before_snapshot == {"lifecycle_phase": "Stem"}
        assert entry.after_snapshot == {"lifecycle_phase": "Embryo"}

    def test_failed_transition_does_not_record_history(self):
        hm = EvolutionHistoryManager()
        lm = LifecycleManager(history_manager=hm)
        lm.register_service("svc-1")
        lm.transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": False,
            "immune_approved": False,
        })
        assert len(hm) == 0

    def test_can_transition_does_not_record_history(self):
        hm = EvolutionHistoryManager()
        lm = LifecycleManager(history_manager=hm)
        lm.register_service("svc-1")
        lm.can_transition("svc-1", LifecyclePhase.EMBRYO, {
            "has_differentiation_plan": True,
            "immune_approved": True,
        })
        assert len(hm) == 0
