"""Meta Controller - Integrated Operator for LSaaS.

Orchestrates the 4-layer architecture (Brain, Body, Nervous System, Immune System)
plus Energy and History management. Drives the control loop:

    Observe → Decide → Verify → Execute

For the PoC, works WITHOUT kopf / real K8s cluster. Events are recorded
in an in-memory list (simulating Kubernetes Events).

Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 8.1, 8.6
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.models import ServicePhase

logger = logging.getLogger(__name__)


class MetaController:
    """Integrates Brain, Body, Nervous System, Immune System, Energy, and History.

    The reconcile() method executes one full control loop cycle.
    Events are recorded in self.events (in-memory list) for testing.
    """

    def __init__(
        self,
        brain: Any,
        body: Any,
        nervous: Any,
        immune: Any,
        energy: Optional[Any] = None,
        history: Optional[Any] = None,
        differentiation_engine: Optional[Any] = None,
        lifecycle: Optional[Any] = None,
    ) -> None:
        self.brain = brain
        self.body = body
        self.nervous = nervous
        self.immune = immune
        self.energy = energy
        self.history = history
        self.differentiation = differentiation_engine
        self.lifecycle = lifecycle

        # In-memory K8s Event log (simulates Kubernetes Events)
        self.events = []  # type: List[Dict[str, Any]]

        # Track Living Service statuses
        self._statuses = {}  # type: Dict[str, str]

        # Kill switch state per service
        self._killed = set()  # type: set

    # ------------------------------------------------------------------
    # Event recording (simulates K8s Events)
    # ------------------------------------------------------------------

    def _record_event(
        self,
        living_service_name: str,
        step: str,
        event_type: str,
        reason: str,
        message: str,
    ) -> Dict[str, Any]:
        """Record a K8s-style event.

        Args:
            living_service_name: Name of the Living Service.
            step: Control loop step (observe, decide, verify, execute, kill_switch).
            event_type: "Normal" or "Warning".
            reason: Short reason string.
            message: Human-readable message.

        Returns:
            The recorded event dict.
        """
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "living_service": living_service_name,
            "step": step,
            "type": event_type,
            "reason": reason,
            "message": message,
        }
        self.events.append(event)
        logger.info(
            "[%s] %s/%s: %s — %s",
            living_service_name, step, event_type, reason, message,
        )
        return event

    # ------------------------------------------------------------------
    # Status management
    # ------------------------------------------------------------------

    def get_status(self, living_service_name: str) -> str:
        """Get the current phase/status of a Living Service."""
        return self._statuses.get(living_service_name, ServicePhase.HEALTHY.value)

    def _set_status(self, living_service_name: str, phase: str) -> None:
        """Update the phase/status of a Living Service."""
        self._statuses[living_service_name] = phase

    # ------------------------------------------------------------------
    # reconcile(): one full control loop cycle
    # ------------------------------------------------------------------

    async def reconcile(self, living_service: Dict[str, Any]) -> Dict[str, Any]:
        """Execute one control loop cycle: Observe → Decide → Verify → Execute.

        Args:
            living_service: Dict simulating the LivingService CRD resource.
                Expected keys:
                - metadata.name (str)
                - spec.energy.totalBudget (float)
                - spec.energy.warningThresholdPercent (float, optional)
                - spec.killSwitch.enabled (bool, optional)

        Returns:
            Dict summarising the cycle result with keys:
                - success (bool)
                - phase (str): resulting Living Service phase
                - steps: dict of step results
                - events_recorded (int): number of events recorded this cycle
        """
        name = _extract_name(living_service)
        events_before = len(self.events)

        # Check kill switch state
        if name in self._killed:
            self._record_event(
                name, "reconcile", "Warning", "KillSwitchActive",
                "Living Service は停止中です。reconcile をスキップします。",
            )
            return {
                "success": False,
                "phase": ServicePhase.STOPPED.value,
                "steps": {},
                "events_recorded": len(self.events) - events_before,
            }

        # Ensure energy budget exists
        self._ensure_energy_budget(name, living_service)

        # --- Lifecycle-aware reconcile ---
        if self.lifecycle is not None:
            lifecycle_phase = self.lifecycle.get_phase(name)
            lifecycle_phase_value = lifecycle_phase.value

            # Stem phase: start differentiation process
            if lifecycle_phase_value == "Stem" and self.differentiation is not None:
                self._record_event(
                    name, "reconcile", "Normal", "DifferentiationStart",
                    "Stem フェーズ: 分化プロセスを開始します。",
                )
                diff_result = await self.differentiation.differentiate(living_service)
                if diff_result.get("success"):
                    self._record_event(
                        name, "reconcile", "Normal", "DifferentiationComplete",
                        "分化プロセスが完了しました。",
                    )
                else:
                    self._record_event(
                        name, "reconcile", "Warning", "DifferentiationFailed",
                        "分化プロセスが失敗しました: {}".format(
                            diff_result.get("error", "unknown")
                        ),
                    )
                return {
                    "success": diff_result.get("success", False),
                    "phase": self.lifecycle.get_phase(name).value,
                    "steps": {"differentiation": diff_result},
                    "events_recorded": len(self.events) - events_before,
                }

            # Embryo phase: monitor resource creation
            if lifecycle_phase_value == "Embryo":
                self._record_event(
                    name, "reconcile", "Normal", "EmbryoMonitor",
                    "Embryo フェーズ: リソース作成を監視中。",
                )
                return {
                    "success": True,
                    "phase": lifecycle_phase_value,
                    "steps": {"monitoring": True},
                    "events_recorded": len(self.events) - events_before,
                }

            # Infant phase: short interval control loop (30s)
            # Falls through to normal control loop below
            if lifecycle_phase_value == "Infant":
                self._record_event(
                    name, "reconcile", "Normal", "InfantLoop",
                    "Infant フェーズ: 短間隔（30秒）制御ループを実行。",
                )

            # Adult phase: normal interval control loop (60s)
            if lifecycle_phase_value == "Adult":
                self._record_event(
                    name, "reconcile", "Normal", "AdultLoop",
                    "Adult フェーズ: 通常間隔（60秒）制御ループを実行。",
                )

        steps = {}  # type: Dict[str, Any]

        # --- Step 1: Observe ---
        metrics, ok = await self._step_observe(name)
        steps["observe"] = {"success": ok, "metrics": metrics}
        if not ok:
            return self._finish_degraded(name, steps, events_before)

        # --- Low energy check (skip evolution, monitoring only) ---
        if self._is_low_energy(name):
            self._record_event(
                name, "reconcile", "Warning", "LowEnergy",
                "エネルギー残量が警告閾値以下のため、進化をスキップし監視のみ実行します。",
            )
            self._set_status(name, ServicePhase.HEALTHY.value)
            steps["decide"] = {"success": True, "skipped": True, "reason": "low_energy"}
            return {
                "success": True,
                "phase": ServicePhase.HEALTHY.value,
                "steps": steps,
                "events_recorded": len(self.events) - events_before,
            }

        # --- Step 2: Decide ---
        proposal, ok = await self._step_decide(name, metrics)
        steps["decide"] = {"success": ok, "proposal": proposal}
        if not ok:
            return self._finish_degraded(name, steps, events_before)

        # No proposal → nothing to do
        if proposal is None:
            self._record_event(
                name, "decide", "Normal", "NoAction",
                "Brain は変更不要と判断しました。",
            )
            # Track stable cycles for lifecycle
            if self.lifecycle is not None:
                current_phase = self.lifecycle.get_phase(name)
                if current_phase.value == "Infant":
                    self.lifecycle.record_stable_cycle(name)
            self._set_status(name, ServicePhase.HEALTHY.value)
            return {
                "success": True,
                "phase": ServicePhase.HEALTHY.value,
                "steps": steps,
                "events_recorded": len(self.events) - events_before,
            }

        # --- Step 3: Verify (Immune System) ---
        decision, ok = await self._step_verify(name, proposal)
        steps["verify"] = {"success": ok, "decision": decision}
        if not ok:
            return self._finish_degraded(name, steps, events_before)

        # If not allowed, record and return
        if decision is not None and not decision.get("allowed", False):
            self._record_event(
                name, "verify", "Warning", "ProposalDenied",
                "Immune System が提案を拒否しました: {}".format(
                    decision.get("violations", [])
                ),
            )
            self._set_status(name, ServicePhase.HEALTHY.value)
            return {
                "success": True,
                "phase": ServicePhase.HEALTHY.value,
                "steps": steps,
                "events_recorded": len(self.events) - events_before,
            }

        # --- Step 4: Execute (Body) ---
        result, ok = await self._step_execute(name, proposal)
        steps["execute"] = {"success": ok, "result": result}
        if not ok:
            return self._finish_degraded(name, steps, events_before)

        # Record energy consumption for the change
        await self._consume_energy_for_change(name, proposal)

        # Track stable cycles for lifecycle (Infant → Adult transition)
        if self.lifecycle is not None:
            current_phase = self.lifecycle.get_phase(name)
            if current_phase.value == "Infant":
                self.lifecycle.record_stable_cycle(name)

        # Success
        self._set_status(name, ServicePhase.HEALTHY.value)
        return {
            "success": True,
            "phase": ServicePhase.HEALTHY.value,
            "steps": steps,
            "events_recorded": len(self.events) - events_before,
        }

    # ------------------------------------------------------------------
    # Control loop steps
    # ------------------------------------------------------------------

    async def _step_observe(self, name: str):
        """Step 1: Collect metrics from Nervous System."""
        try:
            metrics = await self.nervous.collect_metrics(name)
            self._record_event(
                name, "observe", "Normal", "MetricsCollected",
                "メトリクスを収集しました。",
            )
            return metrics, True
        except Exception as exc:
            self._record_event(
                name, "observe", "Warning", "ObserveFailed",
                "メトリクス収集に失敗: {}".format(exc),
            )
            return None, False

    async def _step_decide(self, name: str, metrics: Dict[str, float]):
        """Step 2: Ask Brain to analyze metrics and generate a proposal."""
        try:
            structural_memory = await self.body.get_structural_memory(name)
            energy_remaining = self._get_energy_remaining(name)

            # Build MetricsContext from raw metrics dict
            from src.brain.service import MetricsContext
            ctx = MetricsContext(
                cpu_percent=metrics.get("cpu_percent", 0.0),
                memory_percent=metrics.get("memory_percent", 0.0),
                error_rate_percent=metrics.get("error_rate_percent", 0.0),
                latency_p99_ms=metrics.get("latency_p99_ms", 0.0),
                evolution_count=int(metrics.get("evolution_count", 0)),
                recent_changes=structural_memory.get("recent_changes", []),
            )

            proposal = await self.brain.analyze(ctx, structural_memory, energy_remaining)

            if proposal is not None:
                self._record_event(
                    name, "decide", "Normal", "ProposalGenerated",
                    "Brain が進化提案を生成: {} (Level {})".format(
                        proposal.change_type, proposal.evolution_level
                    ),
                )
            return proposal, True
        except Exception as exc:
            self._record_event(
                name, "decide", "Warning", "DecideFailed",
                "Brain 分析に失敗: {}".format(exc),
            )
            return None, False

    async def _step_verify(self, name: str, proposal: Any):
        """Step 3: Verify proposal with Immune System."""
        try:
            energy_budget_dict = self._get_energy_budget_dict(name)
            proposal_dict = proposal.to_dict() if hasattr(proposal, "to_dict") else proposal

            decision = await self.immune.evaluate_proposal(
                proposal_dict, energy_budget_dict
            )

            decision_dict = decision.to_dict() if hasattr(decision, "to_dict") else decision

            if decision.allowed:
                self._record_event(
                    name, "verify", "Normal", "ProposalApproved",
                    "Immune System が提案を承認しました。",
                )
            else:
                self._record_event(
                    name, "verify", "Normal", "ProposalEvaluated",
                    "Immune System が提案を評価しました。",
                )

            return decision_dict, True
        except Exception as exc:
            self._record_event(
                name, "verify", "Warning", "VerifyFailed",
                "Immune System 評価に失敗: {}".format(exc),
            )
            return None, False

    async def _step_execute(self, name: str, proposal: Any):
        """Step 4: Apply structural change via Body."""
        try:
            proposal_dict = proposal.to_dict() if hasattr(proposal, "to_dict") else proposal
            proposal_dict["living_service_name"] = name

            result = await self.body.apply_change(proposal_dict)

            if result.get("success"):
                self._record_event(
                    name, "execute", "Normal", "ChangeApplied",
                    "構造変更を適用しました。",
                )
            else:
                self._record_event(
                    name, "execute", "Warning", "ChangeFailed",
                    "構造変更の適用に失敗: {}".format(result.get("error", "unknown")),
                )
                return result, False

            # Record in history if available
            if self.history is not None and result.get("entry"):
                entry_data = result["entry"]
                self.history.add_entry(
                    change_type=entry_data.get("change_type", "unknown"),
                    evolution_level=entry_data.get("evolution_level", 1),
                    before_snapshot=entry_data.get("before_snapshot", {}),
                    after_snapshot=entry_data.get("after_snapshot", {}),
                    trigger=entry_data.get("trigger", {}),
                    energy_cost=entry_data.get("energy_cost", 0.0),
                    result=entry_data.get("result", "success"),
                )

            return result, True
        except Exception as exc:
            self._record_event(
                name, "execute", "Warning", "ExecuteFailed",
                "構造変更の実行に失敗: {}".format(exc),
            )
            return None, False

    # ------------------------------------------------------------------
    # Kill Switch
    # ------------------------------------------------------------------

    async def handle_kill_switch(self, living_service_name: str) -> None:
        """Activate Kill Switch: stop all evolution and set phase to Stopped.

        Args:
            living_service_name: Name of the Living Service to stop.
        """
        self._killed.add(living_service_name)
        self._set_status(living_service_name, ServicePhase.STOPPED.value)

        self._record_event(
            living_service_name, "kill_switch", "Warning", "KillSwitchActivated",
            "Kill Switch が発動されました。全ての進化プロセスを中断し、安全停止します。",
        )

        logger.warning(
            "Kill Switch activated for '%s' — all evolution stopped",
            living_service_name,
        )

    # ------------------------------------------------------------------
    # Energy management
    # ------------------------------------------------------------------

    async def update_energy(
        self, living_service_name: str, consumed: float, layer: str
    ) -> None:
        """Record energy consumption for a Living Service.

        Delegates to EnergyManager.consume().

        Args:
            living_service_name: Name of the Living Service.
            consumed: Amount of energy consumed.
            layer: Which layer consumed it ("brain", "body", "nervous").
        """
        if self.energy is None:
            return
        try:
            self.energy.consume(living_service_name, consumed, layer)
        except (KeyError, ValueError) as exc:
            logger.warning(
                "Failed to record energy consumption for '%s': %s",
                living_service_name, exc,
            )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_energy_budget(
        self, name: str, living_service: Dict[str, Any]
    ) -> None:
        """Create an energy budget if one doesn't exist yet."""
        if self.energy is None:
            return
        try:
            self.energy.get_budget(name)
        except KeyError:
            spec = living_service.get("spec", {})
            energy_spec = spec.get("energy", {})
            total = energy_spec.get("totalBudget", 100.0)
            threshold = energy_spec.get("warningThresholdPercent", 20.0)
            self.energy.set_budget(name, total, threshold)

    def _is_low_energy(self, name: str) -> bool:
        """Check if the Living Service is in low-energy state."""
        if self.energy is None:
            return False
        try:
            return self.energy.is_low_energy(name)
        except KeyError:
            return False

    def _get_energy_remaining(self, name: str) -> float:
        """Get remaining energy for a Living Service."""
        if self.energy is None:
            return float("inf")
        try:
            budget = self.energy.get_budget(name)
            return budget.remaining
        except KeyError:
            return float("inf")

    def _get_energy_budget_dict(self, name: str) -> Dict[str, Any]:
        """Get energy budget as a dict for Immune System evaluation."""
        if self.energy is None:
            return {"current_consumed": 0.0, "total_budget": float("inf")}
        try:
            budget = self.energy.get_budget(name)
            return {
                "current_consumed": budget.consumed,
                "total_budget": budget.total,
            }
        except KeyError:
            return {"current_consumed": 0.0, "total_budget": float("inf")}

    async def _consume_energy_for_change(
        self, name: str, proposal: Any
    ) -> None:
        """Consume energy for a successfully applied change."""
        if self.energy is None:
            return
        cost = 0.0
        if hasattr(proposal, "estimated_energy_cost"):
            cost = proposal.estimated_energy_cost
        elif isinstance(proposal, dict):
            cost = proposal.get("estimated_energy_cost", 0.0)
        if cost > 0:
            await self.update_energy(name, cost, "body")

    def _finish_degraded(
        self,
        name: str,
        steps: Dict[str, Any],
        events_before: int,
    ) -> Dict[str, Any]:
        """Set status to Degraded and return a failure result."""
        self._set_status(name, ServicePhase.DEGRADED.value)
        self._record_event(
            name, "reconcile", "Warning", "Degraded",
            "制御ループのステップが失敗したため、ステータスを Degraded に更新しました。",
        )
        return {
            "success": False,
            "phase": ServicePhase.DEGRADED.value,
            "steps": steps,
            "events_recorded": len(self.events) - events_before,
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_name(living_service: Dict[str, Any]) -> str:
    """Extract the Living Service name from a CRD-like dict."""
    metadata = living_service.get("metadata", {})
    name = metadata.get("name", "")
    if not name:
        name = living_service.get("name", "unknown")
    return name
