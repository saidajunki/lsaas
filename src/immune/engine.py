"""Immune System - Constraint engine using OPA (Open Policy Agent).

Evaluates Evolution Proposals against Rego policies via OPA REST API.
Provides local fallback evaluation for testing without a running OPA instance.

Also evaluates DifferentiationPlan against differentiation policies
(resource limits, namespace, image allowlist, port range, cost envelope).

Requirements: 5.1, 5.2, 5.3, 5.4, 5.7
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

import httpx

from src.models import (
    ChangeType,
    EvolutionLevel,
    PolicyDecision,
    PolicyViolation,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Change type → evolution level mapping (mirrors policies/evolution.rego)
# ---------------------------------------------------------------------------

LEVEL1_CHANGES: set[str] = {
    ChangeType.SCALE_CHANGE.value,
    ChangeType.CACHE_ADJUSTMENT.value,
    ChangeType.RETRY_OPTIMIZATION.value,
    ChangeType.CONCURRENCY_ADJUSTMENT.value,
}

LEVEL2_CHANGES: set[str] = {
    ChangeType.DEPENDENCY_UPDATE.value,
    ChangeType.SCHEMA_CHANGE.value,
    ChangeType.MINOR_ARCH_CHANGE.value,
}

LEVEL3_CHANGES: set[str] = {
    ChangeType.IAM_EXPANSION.value,
    ChangeType.DATA_EGRESS.value,
    ChangeType.COST_SPIKE_CHANGE.value,
    ChangeType.SECURITY_BOUNDARY_CHANGE.value,
}

# ---------------------------------------------------------------------------
# Differentiation policy constants (mirrors policies/differentiation.rego)
# ---------------------------------------------------------------------------

ALLOWED_NAMESPACES = {"default", "lsaas-apps", "lsaas-system"}

ALLOWED_IMAGE_PREFIXES = (
    "docker.io/",
    "ghcr.io/",
    "localhost:",
    "lsaas-",
    "python:",
    "node:",
    "nginx:",
)

MIN_PORT = 1024
MAX_PORT = 65535

MAX_CPU_MILLICORES = 4000
MAX_MEMORY_MI = 4096
MIN_CPU_MILLICORES = 50
MIN_MEMORY_MI = 32


def _parse_cpu_millicores(value: str) -> Optional[int]:
    """Parse a K8s CPU string (e.g. '500m', '1') into millicores."""
    if value.endswith("m"):
        try:
            return int(value[:-1])
        except ValueError:
            return None
    try:
        return int(float(value) * 1000)
    except ValueError:
        return None


def _parse_memory_mi(value: str) -> Optional[int]:
    """Parse a K8s memory string (e.g. '512Mi', '1Gi') into MiB."""
    if value.endswith("Mi"):
        try:
            return int(value[:-2])
        except ValueError:
            return None
    if value.endswith("Gi"):
        try:
            return int(float(value[:-2]) * 1024)
        except ValueError:
            return None
    try:
        return int(value)
    except ValueError:
        return None


class ImmuneSystem:
    """Constraint engine that evaluates Evolution Proposals via OPA policies.

    Supports two modes:
    - OPA mode: sends proposals to a running OPA REST API
    - Local fallback mode: evaluates policies locally (for testing / PoC)

    On OPA connection failure, ALL proposals are held (fail-safe).
    """

    def __init__(
        self,
        opa_url: str = "http://localhost:8181",
        policy_path: str = "lsaas/evolution",
        *,
        use_local_fallback: bool = False,
    ) -> None:
        self.opa_url = opa_url.rstrip("/")
        self.policy_path = policy_path
        self.use_local_fallback = use_local_fallback

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def evaluate_proposal(
        self,
        proposal: dict[str, Any],
        energy_budget: dict[str, Any],
        evolution_config: dict[str, Any] | None = None,
    ) -> PolicyDecision:
        """Evaluate an Evolution Proposal against OPA policies.

        Args:
            proposal: Must contain at minimum:
                - evolution_level (int): Brain's self-declared level
                - change_type (str): type of change
                - estimated_energy_cost (float): estimated cost
            energy_budget: Must contain:
                - current_consumed (float)
                - total_budget (float)
            evolution_config: Optional extra config (unused in PoC).

        Returns:
            PolicyDecision with allow/deny, violations, and optional level override.
        """
        opa_input = self._build_opa_input(proposal, energy_budget)

        if self.use_local_fallback:
            return self._evaluate_locally(opa_input)

        return await self._evaluate_via_opa(opa_input)

    def classify_evolution_level(self, change_type: str) -> int:
        """Classify a change type to its evolution level independently.

        This mirrors the Rego policy's change_type_level rule.
        """
        if change_type in LEVEL1_CHANGES:
            return EvolutionLevel.AUTO_APPROVE.value  # 1
        if change_type in LEVEL2_CHANGES:
            return EvolutionLevel.REQUIRE_APPROVAL.value  # 2
        if change_type in LEVEL3_CHANGES:
            return EvolutionLevel.AUTO_DENY.value  # 3
        # Unknown change type → treat as Level 3 (safest)
        return EvolutionLevel.AUTO_DENY.value

    # ------------------------------------------------------------------
    # Differentiation plan evaluation
    # ------------------------------------------------------------------

    async def evaluate_differentiation_plan(
        self,
        plan: Any,
        energy_budget: Dict[str, Any],
        namespace: str = "default",
        allowed_namespaces: Optional[set] = None,
    ) -> PolicyDecision:
        """Evaluate a DifferentiationPlan against differentiation policies.

        Checks resource limits, namespace, container image allowlist,
        port range, and cost envelope.

        Args:
            plan: A DifferentiationPlan (or dict with the same fields).
            energy_budget: Dict with current_consumed and total_budget.
            namespace: Target namespace for the differentiation.
            allowed_namespaces: Override for allowed namespaces (optional).

        Returns:
            PolicyDecision with allow/deny and structured violation details.
        """
        # Build the input for evaluation
        if hasattr(plan, "to_dict"):
            plan_dict = plan.to_dict()
        elif isinstance(plan, dict):
            plan_dict = plan
        else:
            plan_dict = {}

        # Resolve resource limits (plan overrides or blueprint defaults)
        resource_limits = plan_dict.get("resource_overrides", {}) or {}

        opa_input = {
            "container_image": plan_dict.get("container_image", ""),
            "container_port": plan_dict.get("container_port", 8080),
            "estimated_energy_cost": plan_dict.get("estimated_energy_cost", 0.0),
            "current_consumed": energy_budget.get("current_consumed", 0.0),
            "total_budget": energy_budget.get("total_budget", 0.0),
            "namespace": namespace,
            "resource_limits": resource_limits,
        }

        if allowed_namespaces is not None:
            opa_input["allowed_namespaces"] = list(allowed_namespaces)

        if self.use_local_fallback:
            return self._evaluate_differentiation_locally(opa_input)

        return await self._evaluate_differentiation_via_opa(opa_input)

    async def _evaluate_differentiation_via_opa(
        self, opa_input: dict
    ) -> PolicyDecision:
        """Send differentiation plan to OPA for evaluation."""
        url = "{}/v1/data/lsaas/differentiation".format(self.opa_url)
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json={"input": opa_input})
                resp.raise_for_status()
                result = resp.json().get("result", {})
                return self._parse_differentiation_opa_result(result, opa_input)
        except (httpx.HTTPError, httpx.ConnectError, Exception) as exc:
            logger.error(
                "OPA connection failed for differentiation: %s — holding plan", exc
            )
            return self._fail_safe_decision(str(exc))

    def _parse_differentiation_opa_result(
        self, result: dict, opa_input: dict
    ) -> PolicyDecision:
        """Convert OPA differentiation result into a PolicyDecision."""
        allow = result.get("allow", False)
        deny = result.get("deny", False)
        raw_violations = result.get("violations", [])

        violations = [
            PolicyViolation(
                policy_name="differentiation-policy",
                proposal_detail=opa_input.get("container_image", ""),
                reason=v,
            )
            for v in raw_violations
        ]

        checked = []  # type: List[Dict[str, Any]]
        if allow:
            checked.append({"name": "differentiation-policy", "result": "pass"})
        if deny:
            checked.append({"name": "differentiation-policy", "result": "fail"})
        if not allow and not deny:
            checked.append({"name": "differentiation-policy", "result": "unknown"})

        return PolicyDecision(
            allowed=allow and not deny,
            evolution_level_override=None,
            checked_policies=checked,
            violations=violations,
        )

    def _evaluate_differentiation_locally(
        self, opa_input: dict
    ) -> PolicyDecision:
        """Evaluate differentiation plan locally (mirrors differentiation.rego)."""
        violations = []  # type: List[PolicyViolation]
        image = opa_input.get("container_image", "")
        port = opa_input.get("container_port", 8080)
        namespace = opa_input.get("namespace", "default")
        estimated_cost = opa_input.get("estimated_energy_cost", 0.0)
        current_consumed = opa_input.get("current_consumed", 0.0)
        total_budget = opa_input.get("total_budget", 0.0)
        resource_limits = opa_input.get("resource_limits", {})
        allowed_ns = set(
            opa_input.get("allowed_namespaces", ALLOWED_NAMESPACES)
        )

        # --- Resource limits checks ---
        cpu_req = resource_limits.get("cpu_request", "")
        if cpu_req:
            cpu_val = _parse_cpu_millicores(cpu_req)
            if cpu_val is not None and cpu_val < MIN_CPU_MILLICORES:
                violations.append(PolicyViolation(
                    policy_name="resource-limits",
                    proposal_detail=cpu_req,
                    reason="CPU request {} is below minimum {}m".format(
                        cpu_req, MIN_CPU_MILLICORES
                    ),
                ))

        cpu_lim = resource_limits.get("cpu_limit", "")
        if cpu_lim:
            cpu_val = _parse_cpu_millicores(cpu_lim)
            if cpu_val is not None and cpu_val > MAX_CPU_MILLICORES:
                violations.append(PolicyViolation(
                    policy_name="resource-limits",
                    proposal_detail=cpu_lim,
                    reason="CPU limit {} exceeds maximum {}m".format(
                        cpu_lim, MAX_CPU_MILLICORES
                    ),
                ))

        mem_req = resource_limits.get("memory_request", "")
        if mem_req:
            mem_val = _parse_memory_mi(mem_req)
            if mem_val is not None and mem_val < MIN_MEMORY_MI:
                violations.append(PolicyViolation(
                    policy_name="resource-limits",
                    proposal_detail=mem_req,
                    reason="Memory request {} is below minimum {}Mi".format(
                        mem_req, MIN_MEMORY_MI
                    ),
                ))

        mem_lim = resource_limits.get("memory_limit", "")
        if mem_lim:
            mem_val = _parse_memory_mi(mem_lim)
            if mem_val is not None and mem_val > MAX_MEMORY_MI:
                violations.append(PolicyViolation(
                    policy_name="resource-limits",
                    proposal_detail=mem_lim,
                    reason="Memory limit {} exceeds maximum {}Mi".format(
                        mem_lim, MAX_MEMORY_MI
                    ),
                ))

        # --- Namespace constraint ---
        if namespace not in allowed_ns:
            violations.append(PolicyViolation(
                policy_name="namespace-constraint",
                proposal_detail=namespace,
                reason="Namespace '{}' is not in the allowed list".format(namespace),
            ))

        # --- Container image allowlist ---
        if image and not any(image.startswith(p) for p in ALLOWED_IMAGE_PREFIXES):
            violations.append(PolicyViolation(
                policy_name="image-allowlist",
                proposal_detail=image,
                reason="Container image '{}' is not in the allowed image list".format(
                    image
                ),
            ))

        # --- Port range ---
        if port < MIN_PORT:
            violations.append(PolicyViolation(
                policy_name="port-range",
                proposal_detail=str(port),
                reason="Container port {} is below minimum {}".format(port, MIN_PORT),
            ))
        if port > MAX_PORT:
            violations.append(PolicyViolation(
                policy_name="port-range",
                proposal_detail=str(port),
                reason="Container port {} exceeds maximum {}".format(port, MAX_PORT),
            ))

        # --- Cost envelope ---
        if (estimated_cost + current_consumed) > total_budget:
            violations.append(PolicyViolation(
                policy_name="cost-envelope",
                proposal_detail=str(estimated_cost),
                reason="Cost envelope exceeded: estimated {:.2f} + consumed {:.2f} > budget {:.2f}".format(
                    estimated_cost, current_consumed, total_budget
                ),
            ))

        # --- Build decision ---
        allowed = len(violations) == 0
        checked = []  # type: List[Dict[str, Any]]
        if allowed:
            checked.append({"name": "differentiation-policy", "result": "pass"})
        else:
            checked.append({"name": "differentiation-policy", "result": "fail"})

        return PolicyDecision(
            allowed=allowed,
            evolution_level_override=None,
            checked_policies=checked,
            violations=violations,
        )

    # ------------------------------------------------------------------
    # Internal: build OPA input
    # ------------------------------------------------------------------

    @staticmethod
    def _build_opa_input(
        proposal: dict[str, Any],
        energy_budget: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "evolution_level": proposal["evolution_level"],
            "change_type": proposal["change_type"],
            "estimated_energy_cost": proposal.get("estimated_energy_cost", 0.0),
            "current_consumed": energy_budget.get("current_consumed", 0.0),
            "total_budget": energy_budget.get("total_budget", 0.0),
        }

    # ------------------------------------------------------------------
    # OPA REST API evaluation
    # ------------------------------------------------------------------

    async def _evaluate_via_opa(self, opa_input: dict) -> PolicyDecision:
        """Send input to OPA and interpret the response."""
        url = f"{self.opa_url}/v1/data/{self.policy_path}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json={"input": opa_input})
                resp.raise_for_status()
                result = resp.json().get("result", {})
                return self._parse_opa_result(result, opa_input)
        except (httpx.HTTPError, httpx.ConnectError, Exception) as exc:
            logger.error("OPA connection failed: %s — holding all proposals", exc)
            return self._fail_safe_decision(str(exc))

    def _parse_opa_result(
        self, result: dict, opa_input: dict
    ) -> PolicyDecision:
        """Convert raw OPA result dict into a PolicyDecision."""
        allow = result.get("allow", False)
        deny = result.get("deny", False)
        needs_approval = result.get("needs_approval", False)
        raw_violations = result.get("violations", [])
        reclassified = result.get("reclassified_level", 0)

        violations = [
            PolicyViolation(
                policy_name="evolution-policy",
                proposal_detail=opa_input.get("change_type", ""),
                reason=v,
            )
            for v in raw_violations
        ]

        checked_policies = self._build_checked_policies(allow, deny, needs_approval)

        # Determine final decision
        if deny:
            allowed = False
        elif allow:
            allowed = True
        elif needs_approval:
            allowed = False  # held for approval
        else:
            allowed = False  # default deny

        level_override = reclassified if reclassified > 0 else None

        return PolicyDecision(
            allowed=allowed,
            evolution_level_override=level_override,
            checked_policies=checked_policies,
            violations=violations,
        )

    # ------------------------------------------------------------------
    # Local fallback evaluation (mirrors Rego logic in Python)
    # ------------------------------------------------------------------

    def _evaluate_locally(self, opa_input: dict) -> PolicyDecision:
        """Evaluate proposal locally without OPA (for testing)."""
        evolution_level: int = opa_input["evolution_level"]
        change_type: str = opa_input["change_type"]
        estimated_cost: float = opa_input["estimated_energy_cost"]
        current_consumed: float = opa_input["current_consumed"]
        total_budget: float = opa_input["total_budget"]

        violations: list[PolicyViolation] = []
        cost_ok = (estimated_cost + current_consumed) <= total_budget

        # Cost envelope violation
        if not cost_ok:
            violations.append(PolicyViolation(
                policy_name="cost-envelope",
                proposal_detail=change_type,
                reason=(
                    f"コスト上限超過: 提案コスト {estimated_cost:.2f} "
                    f"+ 消費済み {current_consumed:.2f} > 予算 {total_budget:.2f}"
                ),
            ))

        # Level 3 change type violation
        if change_type in LEVEL3_CHANGES:
            violations.append(PolicyViolation(
                policy_name="evolution-level",
                proposal_detail=change_type,
                reason=f"Level 3 変更種別 '{change_type}' は自動禁止",
            ))

        # Explicit Level 3 declared by Brain (but change type is not level3)
        if evolution_level == 3 and change_type not in LEVEL3_CHANGES:
            violations.append(PolicyViolation(
                policy_name="evolution-level",
                proposal_detail=change_type,
                reason=f"進化レベル 3 の提案は自動拒否: change_type='{change_type}'",
            ))

        # Reclassification: override Brain's level if change type warrants stricter
        classified_level = self.classify_evolution_level(change_type)
        level_override: int | None = None
        if classified_level > evolution_level:
            level_override = classified_level

        # Determine allow / deny / needs_approval
        is_deny = (
            evolution_level == 3
            or change_type in LEVEL3_CHANGES
            or not cost_ok
        )

        is_allow = (
            not is_deny
            and evolution_level == 1
            and change_type in LEVEL1_CHANGES
            and cost_ok
        )

        is_needs_approval = (
            not is_deny
            and not is_allow
            and evolution_level == 2
            and change_type in LEVEL2_CHANGES
            and cost_ok
        )

        checked_policies = self._build_checked_policies(is_allow, is_deny, is_needs_approval)

        # After reclassification, re-evaluate the effective level
        effective_level = level_override if level_override is not None else evolution_level
        if not is_deny and effective_level == 3:
            is_deny = True
            is_allow = False
            violations.append(PolicyViolation(
                policy_name="reclassification",
                proposal_detail=change_type,
                reason=f"再分類により Level 3 に引き上げ: '{change_type}'",
            ))
        elif not is_deny and not is_allow and effective_level == 2:
            is_needs_approval = True

        allowed = is_allow and not is_deny

        return PolicyDecision(
            allowed=allowed,
            evolution_level_override=level_override,
            checked_policies=checked_policies,
            violations=violations,
        )

    # ------------------------------------------------------------------
    # Fail-safe: OPA unreachable → hold everything
    # ------------------------------------------------------------------

    @staticmethod
    def _fail_safe_decision(error_detail: str) -> PolicyDecision:
        """Return a fail-safe decision that holds all proposals."""
        return PolicyDecision(
            allowed=False,
            evolution_level_override=None,
            checked_policies=[{"name": "fail-safe", "result": "hold"}],
            violations=[
                PolicyViolation(
                    policy_name="opa-connection",
                    proposal_detail="",
                    reason=f"OPA 接続失敗のため全提案を保留: {error_detail}",
                )
            ],
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_checked_policies(
        allow: bool, deny: bool, needs_approval: bool
    ) -> list[dict]:
        policies = []
        if allow:
            policies.append({"name": "evolution-level", "result": "pass"})
            policies.append({"name": "cost-envelope", "result": "pass"})
        if deny:
            policies.append({"name": "evolution-level", "result": "fail"})
        if needs_approval:
            policies.append({"name": "evolution-level", "result": "needs_approval"})
        if not allow and not deny and not needs_approval:
            policies.append({"name": "default-deny", "result": "fail"})
        return policies
