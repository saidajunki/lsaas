"""ライフサイクル管理: Stem → Embryo → Infant → Adult のフェーズ遷移。

Living Service の成長過程を管理する。各フェーズ遷移には条件があり、
条件を満たさない場合は拒否され、不足条件の詳細が返却される。

Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.models import LifecyclePhase


# 有効な遷移の定義
VALID_TRANSITIONS = {
    LifecyclePhase.STEM: [LifecyclePhase.EMBRYO],
    LifecyclePhase.EMBRYO: [LifecyclePhase.INFANT, LifecyclePhase.STEM],
    LifecyclePhase.INFANT: [LifecyclePhase.ADULT, LifecyclePhase.EMBRYO],
    LifecyclePhase.ADULT: [],
}

# Adult 遷移に必要なデフォルト安定サイクル数
DEFAULT_STABLE_THRESHOLD = 5


@dataclass
class TransitionResult:
    """フェーズ遷移の結果。"""
    success: bool
    from_phase: str
    to_phase: str
    reason: str
    timestamp: str = ""
    unmet_conditions: List[str] = field(default_factory=list)


class LifecycleManager:
    """ライフサイクルフェーズの遷移を管理する。

    各 Living Service のフェーズ状態と安定サイクルカウントを追跡し、
    遷移条件の検証と遷移の実行を行う。遷移履歴はコールバック経由で
    EvolutionHistoryManager に記録される。
    """

    def __init__(
        self,
        stable_threshold: int = DEFAULT_STABLE_THRESHOLD,
        history_manager: Optional[Any] = None,
    ) -> None:
        self._phases = {}  # type: Dict[str, LifecyclePhase]
        self._stable_count = {}  # type: Dict[str, int]
        self._transition_history = {}  # type: Dict[str, List[TransitionResult]]
        self.stable_threshold = stable_threshold
        self.history_manager = history_manager

    def register_service(self, service_name: str) -> None:
        """新規サービスを Stem フェーズで登録する。"""
        self._phases[service_name] = LifecyclePhase.STEM
        self._stable_count[service_name] = 0
        self._transition_history.setdefault(service_name, [])

    def get_phase(self, service_name: str) -> LifecyclePhase:
        """現在のフェーズを取得する。未登録の場合は Stem を返す。"""
        return self._phases.get(service_name, LifecyclePhase.STEM)

    def get_stable_count(self, service_name: str) -> int:
        """現在の安定サイクル数を取得する。"""
        return self._stable_count.get(service_name, 0)

    def get_transition_history(self, service_name: str) -> List[TransitionResult]:
        """遷移履歴を取得する。"""
        return list(self._transition_history.get(service_name, []))

    def can_transition(
        self,
        service_name: str,
        target: LifecyclePhase,
        context: Optional[Dict[str, Any]] = None,
    ) -> TransitionResult:
        """遷移条件を検証し、結果を返す。実際の遷移は行わない。"""
        if context is None:
            context = {}

        current = self.get_phase(service_name)
        now = datetime.now(timezone.utc).isoformat()

        # 有効な遷移先かチェック
        valid_targets = VALID_TRANSITIONS.get(current, [])
        if target not in valid_targets:
            return TransitionResult(
                success=False,
                from_phase=current.value,
                to_phase=target.value,
                reason="無効な遷移: {} → {} は許可されていません".format(
                    current.value, target.value
                ),
                timestamp=now,
            )

        # 遷移条件の検証
        unmet = self._check_conditions(current, target, context)
        if unmet:
            return TransitionResult(
                success=False,
                from_phase=current.value,
                to_phase=target.value,
                reason="遷移条件を満たしていません",
                timestamp=now,
                unmet_conditions=unmet,
            )

        return TransitionResult(
            success=True,
            from_phase=current.value,
            to_phase=target.value,
            reason="遷移条件を全て満たしています",
            timestamp=now,
        )

    def transition(
        self,
        service_name: str,
        target: LifecyclePhase,
        context: Optional[Dict[str, Any]] = None,
    ) -> TransitionResult:
        """フェーズ遷移を実行する。条件を満たさない場合は拒否する。"""
        result = self.can_transition(service_name, target, context)

        if not result.success:
            return result

        old_phase = self.get_phase(service_name)
        self._phases[service_name] = target
        self._transition_history.setdefault(service_name, []).append(result)

        # 安定カウントのリセット（新フェーズに入ったら）
        if target == LifecyclePhase.INFANT:
            self._stable_count[service_name] = 0

        # Evolution History に記録
        self._record_transition(service_name, old_phase, target, result.timestamp)

        return result

    def record_stable_cycle(self, service_name: str) -> int:
        """安定した制御ループサイクルを記録する。現在のカウントを返す。"""
        self._stable_count[service_name] = (
            self._stable_count.get(service_name, 0) + 1
        )
        return self._stable_count[service_name]

    def reset_stable_count(self, service_name: str) -> None:
        """安定カウントをリセットする（Degraded 発生時）。"""
        self._stable_count[service_name] = 0

    def is_ready_for_adult(self, service_name: str) -> bool:
        """Adult 遷移に必要な安定サイクル数に達しているか。"""
        return self.get_stable_count(service_name) >= self.stable_threshold

    # ------------------------------------------------------------------
    # 遷移条件チェック
    # ------------------------------------------------------------------

    def _check_conditions(
        self,
        current: LifecyclePhase,
        target: LifecyclePhase,
        context: Dict[str, Any],
    ) -> List[str]:
        """遷移条件を検証し、未達条件のリストを返す。空なら全条件クリア。"""
        unmet = []  # type: List[str]

        if current == LifecyclePhase.STEM and target == LifecyclePhase.EMBRYO:
            # Stem → Embryo: Plan 存在 + Immune 承認
            if not context.get("has_differentiation_plan", False):
                unmet.append("Differentiation Plan が存在しません")
            if not context.get("immune_approved", False):
                unmet.append("Immune System の承認が得られていません")

        elif current == LifecyclePhase.EMBRYO and target == LifecyclePhase.INFANT:
            # Embryo → Infant: インフラ Running
            if not context.get("infrastructure_running", False):
                unmet.append(
                    "基本インフラ（Deployment、Service）が Running 状態ではありません"
                )

        elif current == LifecyclePhase.EMBRYO and target == LifecyclePhase.STEM:
            # Embryo → Stem: ロールバック（条件なし、常に許可）
            pass

        elif current == LifecyclePhase.INFANT and target == LifecyclePhase.ADULT:
            # Infant → Adult: 安定サイクル達成
            service_name = context.get("service_name", "")
            if not context.get("metrics_healthy", False):
                unmet.append("メトリクス収集が正常に動作していません")
            count = self._stable_count.get(service_name, 0)
            if count < self.stable_threshold:
                unmet.append(
                    "安定サイクル数が不足しています（現在: {}, 必要: {}）".format(
                        count, self.stable_threshold
                    )
                )

        elif current == LifecyclePhase.INFANT and target == LifecyclePhase.EMBRYO:
            # Infant → Embryo: 重大障害（条件なし、常に許可）
            pass

        return unmet

    # ------------------------------------------------------------------
    # 履歴記録
    # ------------------------------------------------------------------

    def _record_transition(
        self,
        service_name: str,
        old_phase: LifecyclePhase,
        new_phase: LifecyclePhase,
        timestamp: str,
    ) -> None:
        """Evolution History にライフサイクル遷移を記録する。"""
        if self.history_manager is None:
            return

        self.history_manager.add_entry(
            change_type="lifecycle_transition",
            evolution_level=1,
            before_snapshot={"lifecycle_phase": old_phase.value},
            after_snapshot={"lifecycle_phase": new_phase.value},
            trigger={
                "type": "lifecycle",
                "detail": "{} → {}".format(old_phase.value, new_phase.value),
            },
            energy_cost=0.0,
            result="success",
            timestamp=timestamp,
        )
