"""Energy Manager for LSaaS.

Manages energy budgets (cost tracking) for Living Services.
Each Living Service has an energy budget that is consumed by Brain (LLM),
Body (infra), and Nervous System (monitoring) operations.

For the PoC, budgets are stored in-memory (dict) since we don't have K8s running.

Requirements: 8.1, 8.2, 8.3, 8.6
"""

from __future__ import annotations

import copy
from typing import Dict, Optional

from src.models import EnergyBudget, EnergyBreakdown, ServicePhase


# Valid layer names for energy consumption
VALID_LAYERS = ("brain", "body", "nervous")

# Default cost estimates per operation type
DEFAULT_COST_ESTIMATES = {
    "llm_call": 0.01,
    "infra_change": 0.05,
    "monitoring_collection": 0.001,
    "scale_change": 0.05,
    "cache_adjustment": 0.02,
    "retry_optimization": 0.01,
    "dependency_update": 0.10,
    "schema_change": 0.15,
    "minor_arch_change": 0.20,
}


class EnergyManager:
    """Energy management with per-layer cost tracking and budget enforcement.

    Uses an in-memory dict to store budgets per Living Service for the PoC.
    """

    def __init__(self):
        # In-memory store: service_name -> EnergyBudget
        self._budgets: Dict[str, EnergyBudget] = {}

    def set_budget(
        self,
        living_service_name: str,
        total: float,
        warning_threshold_percent: float = 20.0,
    ) -> EnergyBudget:
        """Allocate an energy budget for a Living Service.

        Creates a fresh budget with zero consumption.

        Args:
            living_service_name: Name of the Living Service.
            total: Total energy (cost in USD) to allocate.
            warning_threshold_percent: Percentage threshold for low-energy warning.

        Returns:
            The newly created EnergyBudget.

        Raises:
            ValueError: If total is negative.
        """
        if total < 0:
            raise ValueError("total energy budget must be non-negative")
        budget = EnergyBudget(
            total=total,
            consumed=0.0,
            remaining=total,
            breakdown=EnergyBreakdown(brain=0.0, body=0.0, nervous=0.0),
            warning_threshold_percent=warning_threshold_percent,
        )
        self._budgets[living_service_name] = budget
        return copy.deepcopy(budget)

    def get_budget(self, living_service_name: str) -> EnergyBudget:
        """Retrieve the current energy budget for a Living Service.

        Args:
            living_service_name: Name of the Living Service.

        Returns:
            A copy of the current EnergyBudget.

        Raises:
            KeyError: If no budget exists for the given service.
        """
        if living_service_name not in self._budgets:
            raise KeyError(
                f"No energy budget found for '{living_service_name}'"
            )
        return copy.deepcopy(self._budgets[living_service_name])

    def consume(
        self,
        living_service_name: str,
        amount: float,
        layer: str,
    ) -> EnergyBudget:
        """Consume energy from a Living Service's budget.

        Updates remaining, consumed, and the layer-specific breakdown atomically.

        Invariants maintained after every call:
          - remaining == total - consumed
          - breakdown.brain + breakdown.body + breakdown.nervous == consumed

        Args:
            living_service_name: Name of the Living Service.
            amount: Energy amount to consume (must be > 0).
            layer: Which layer is consuming ("brain", "body", or "nervous").

        Returns:
            Updated EnergyBudget (copy).

        Raises:
            KeyError: If no budget exists for the given service.
            ValueError: If amount is negative or layer is invalid.
        """
        if amount < 0:
            raise ValueError("consumption amount must be non-negative")
        if layer not in VALID_LAYERS:
            raise ValueError(
                f"Invalid layer '{layer}'. Must be one of {VALID_LAYERS}"
            )

        budget = self._budgets.get(living_service_name)
        if budget is None:
            raise KeyError(
                f"No energy budget found for '{living_service_name}'"
            )

        # Update layer breakdown
        current_layer_value = getattr(budget.breakdown, layer)
        setattr(budget.breakdown, layer, current_layer_value + amount)

        # Update consumed and remaining atomically
        budget.consumed = budget.breakdown.total_consumed()
        budget.remaining = budget.total - budget.consumed

        return copy.deepcopy(budget)

    def can_afford(self, living_service_name: str, cost: float) -> bool:
        """Check if a Living Service can afford a given energy cost.

        Args:
            living_service_name: Name of the Living Service.
            cost: The energy cost to check.

        Returns:
            True if remaining energy >= cost.

        Raises:
            KeyError: If no budget exists for the given service.
        """
        budget = self.get_budget(living_service_name)
        return budget.can_afford(cost)

    def is_low_energy(self, living_service_name: str) -> bool:
        """Check if a Living Service is in low-energy state.

        Low energy means remaining percentage is below the warning threshold.
        When low, only monitoring and self-repair should be allowed.

        Args:
            living_service_name: Name of the Living Service.

        Returns:
            True if energy is below warning threshold.

        Raises:
            KeyError: If no budget exists for the given service.
        """
        budget = self.get_budget(living_service_name)
        return budget.is_low_energy()

    def estimate_request(self, request: dict) -> dict:
        """Estimate the energy cost for an external request.

        Args:
            request: A dict describing the request. Expected keys:
                - "type": The operation type (e.g. "llm_call", "scale_change").
                - "count" (optional): Number of operations (default 1).
                - "description" (optional): Human-readable description.

        Returns:
            A dict with:
                - "estimated_cost": The estimated energy cost.
                - "type": The operation type.
                - "description": The request description.
                - "breakdown": Per-operation cost details.
        """
        op_type = request.get("type", "unknown")
        count = request.get("count", 1)
        description = request.get("description", "")

        per_op_cost = DEFAULT_COST_ESTIMATES.get(op_type, 0.05)
        estimated_cost = per_op_cost * count

        return {
            "estimated_cost": estimated_cost,
            "type": op_type,
            "description": description,
            "breakdown": {
                "per_operation_cost": per_op_cost,
                "operation_count": count,
            },
        }

    def check_and_consume(
        self,
        living_service_name: str,
        amount: float,
        layer: str,
    ) -> Optional[EnergyBudget]:
        """Check affordability and consume energy in one step.

        Returns the updated budget if affordable, or None if not.

        Args:
            living_service_name: Name of the Living Service.
            amount: Energy amount to consume.
            layer: Which layer is consuming.

        Returns:
            Updated EnergyBudget if affordable, None otherwise.

        Raises:
            KeyError: If no budget exists for the given service.
            ValueError: If amount is negative or layer is invalid.
        """
        if not self.can_afford(living_service_name, amount):
            return None
        return self.consume(living_service_name, amount, layer)

    def get_status(self, living_service_name: str) -> dict:
        """Get a status summary for a Living Service's energy.

        Useful for exposing energy status in the Living Service CRD status field.

        Args:
            living_service_name: Name of the Living Service.

        Returns:
            Dict with allocated, consumed, remaining, breakdown, and low_energy flag.

        Raises:
            KeyError: If no budget exists for the given service.
        """
        budget = self.get_budget(living_service_name)
        return {
            "allocated": budget.total,
            "consumed": budget.consumed,
            "remaining": budget.remaining,
            "breakdown": {
                "brain": budget.breakdown.brain,
                "body": budget.breakdown.body,
                "nervous": budget.breakdown.nervous,
            },
            "low_energy": budget.is_low_energy(),
            "warning_threshold_percent": budget.warning_threshold_percent,
        }
