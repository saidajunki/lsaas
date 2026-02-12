"""分化エンジン（Differentiation Engine）: 分化プロセスを統合的に管理する。

目的分析 → 検証 → マージ → リソース作成 → ヘルスチェック → 遷移
の一連のプロセスを統合実行する。

Requirements: 3.1, 4.1, 5.1, 9.1, 9.4
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from src.differentiation.genetic_blueprint import GeneticBlueprint
from src.differentiation.lifecycle import LifecycleManager
from src.differentiation.plan import DifferentiationPlan
from src.differentiation.resource_builder import K8sResourceBuilder
from src.models import LifecyclePhase

logger = logging.getLogger(__name__)


class DifferentiationEngine:
    """分化プロセスを統合的に管理するエンジン。

    Brain による目的分析、Immune System による検証、
    遺伝子 + 分化要素のマージ、K8s リソース作成、
    ヘルスチェック、ライフサイクル遷移を一連のプロセスとして実行する。
    """

    def __init__(
        self,
        brain,
        body,
        immune,
        energy,
        genetic_blueprint: GeneticBlueprint,
        lifecycle: LifecycleManager,
    ) -> None:
        self.brain = brain
        self.body = body
        self.immune = immune
        self.energy = energy
        self.blueprint = genetic_blueprint
        self.lifecycle = lifecycle
        self.resource_builder = K8sResourceBuilder(genetic_blueprint)
        self._events = []  # type: List[Dict[str, Any]]

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def differentiate(
        self,
        living_service: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Execute the full differentiation process.

        Steps:
        1. Purpose analysis -> DifferentiationPlan generation
        2. Immune System verification
        3. Genetic + differentiation merge -> K8s manifests
        4. K8s resource creation
        5. Health check
        6. Lifecycle transition

        Args:
            living_service: Dict with at minimum:
                - name (str)
                - purpose (str)
                - namespace (str, default "default")
                - energy_remaining (float)

        Returns:
            Dict with success, events, summary, and optional error.
        """
        name = living_service.get("name", "unknown")
        purpose = living_service.get("purpose", "")
        namespace = living_service.get("namespace", "default")
        energy_remaining = living_service.get("energy_remaining", 0.0)
        start_time = time.time()
        self._events = []

        self._record_event(name, "differentiation_started", {
            "purpose": purpose,
            "namespace": namespace,
        })

        try:
            # Step 1: Purpose analysis
            plan = await self._analyze_purpose(purpose, energy_remaining)
            self._record_event(name, "purpose_analyzed", {
                "container_image": plan.container_image,
                "estimated_energy_cost": plan.estimated_energy_cost,
            })

            # Step 2: Immune System verification
            decision = await self._verify_plan(plan, {
                "current_consumed": living_service.get("energy_consumed", 0.0),
                "total_budget": living_service.get("energy_total", energy_remaining),
            }, namespace)

            if not decision.allowed:
                violations = [v.to_dict() for v in decision.violations]
                self._record_event(name, "plan_rejected", {
                    "violations": violations,
                })
                return {
                    "success": False,
                    "events": list(self._events),
                    "error": "Differentiation plan rejected by Immune System",
                    "violations": violations,
                }

            self._record_event(name, "plan_approved", {})

            # Step 3: Build K8s manifests
            manifests = self._build_infrastructure(name, namespace, plan)
            self._record_event(name, "manifests_built", {
                "count": len(manifests),
            })

            # Step 4: Create K8s resources
            create_result = await self.body.create_resources(manifests, namespace)
            if not create_result.get("success", False):
                error = create_result.get("error", "Unknown creation error")
                self._record_event(name, "resource_creation_failed", {
                    "error": error,
                    "recommendation": "Check resource manifests and cluster state",
                })
                # Rollback lifecycle to Stem
                self.lifecycle.transition(
                    name, LifecyclePhase.STEM,
                    {"rollback": True, "reason": error},
                )
                return {
                    "success": False,
                    "events": list(self._events),
                    "error": error,
                }

            self._record_event(name, "resources_created", {
                "created": create_result.get("created", []),
            })

            # Step 5: Health check
            healthy = await self._health_check(name, namespace)
            if not healthy:
                self._record_event(name, "health_check_failed", {
                    "recommendation": "Check pod logs and resource status",
                })
                return {
                    "success": False,
                    "events": list(self._events),
                    "error": "Health check failed after resource creation",
                }

            self._record_event(name, "health_check_passed", {})

            # Step 6: Lifecycle transition Stem -> Embryo -> Infant
            # Transition to Embryo (plan approved + resources created)
            embryo_result = self.lifecycle.transition(
                name, LifecyclePhase.EMBRYO,
                {"has_differentiation_plan": True, "immune_approved": True},
            )
            if embryo_result.success:
                self._record_event(name, "phase_transition", {
                    "from": embryo_result.from_phase,
                    "to": embryo_result.to_phase,
                })

            # Transition to Infant (infrastructure running)
            infant_result = self.lifecycle.transition(
                name, LifecyclePhase.INFANT,
                {"infrastructure_running": True},
            )
            if infant_result.success:
                self._record_event(name, "phase_transition", {
                    "from": infant_result.from_phase,
                    "to": infant_result.to_phase,
                })

            elapsed = time.time() - start_time
            summary = {
                "duration_seconds": round(elapsed, 2),
                "resources_created": len(create_result.get("created", [])),
                "energy_consumed": plan.estimated_energy_cost,
                "final_phase": self.lifecycle.get_phase(name).value,
            }

            self._record_event(name, "differentiation_completed", summary)

            return {
                "success": True,
                "events": list(self._events),
                "summary": summary,
                "plan": plan.to_dict(),
            }

        except Exception as exc:
            error_msg = str(exc)
            self._record_event(name, "differentiation_error", {
                "error": error_msg,
                "recommendation": "Review logs and retry",
            })
            logger.error("Differentiation failed for '%s': %s", name, error_msg)
            return {
                "success": False,
                "events": list(self._events),
                "error": error_msg,
            }

    def get_events(self) -> List[Dict[str, Any]]:
        """Get all recorded events from the last differentiation."""
        return list(self._events)

    # ------------------------------------------------------------------
    # Internal steps
    # ------------------------------------------------------------------

    async def _analyze_purpose(
        self, purpose: str, energy_remaining: float
    ) -> DifferentiationPlan:
        """Delegate purpose analysis to Brain."""
        return await self.brain.analyze_purpose(purpose, energy_remaining)

    async def _verify_plan(
        self,
        plan: DifferentiationPlan,
        energy_budget: Dict[str, Any],
        namespace: str = "default",
    ):
        """Delegate plan verification to Immune System."""
        return await self.immune.evaluate_differentiation_plan(
            plan, energy_budget, namespace=namespace
        )

    def _build_infrastructure(
        self,
        name: str,
        namespace: str,
        plan: DifferentiationPlan,
    ) -> List[Dict[str, Any]]:
        """Build K8s manifests by merging genetic blueprint + plan."""
        return self.resource_builder.build_all(name, namespace, plan)

    async def _health_check(
        self, name: str, namespace: str
    ) -> bool:
        """Check health of created resources."""
        status = await self.body.check_resource_status(name, namespace)
        return status.get("status") == "Running"

    # ------------------------------------------------------------------
    # Event recording
    # ------------------------------------------------------------------

    def _record_event(
        self,
        service_name: str,
        event_type: str,
        detail: Dict[str, Any],
    ) -> None:
        """Record a differentiation event."""
        event = {
            "service": service_name,
            "type": event_type,
            "detail": detail,
            "timestamp": time.time(),
        }
        self._events.append(event)
        logger.info(
            "Differentiation event [%s] %s: %s",
            service_name, event_type, detail,
        )
