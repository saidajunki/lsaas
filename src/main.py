"""LSaaS Meta Controller - kopf operator entrypoint.

Initializes all components (Brain, Body, Nervous, Immune, Energy, History),
wires them into MetaController, and registers kopf handlers for LivingService
custom resources.

Configuration is read from environment variables (populated via ConfigMap).

Requirements: 6.1
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional

import kopf

from src.brain.service import BrainService
from src.body.manager import BodyManager
from src.controller.operator import MetaController
from src.differentiation.engine import DifferentiationEngine
from src.differentiation.genetic_blueprint import GeneticBlueprint
from src.differentiation.lifecycle import LifecycleManager
from src.energy.manager import EnergyManager
from src.history.manager import EvolutionHistoryManager
from src.immune.engine import ImmuneSystem
from src.nervous.collector import NervousSystem

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration from environment variables
# ---------------------------------------------------------------------------


def _get_config():
    # type: () -> Dict[str, Any]
    """Read operator configuration from environment variables."""
    return {
        # LLM / Brain
        "llm_provider": os.environ.get("LLM_PROVIDER", "openai"),
        "llm_model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
        "llm_url": os.environ.get(
            "LLM_URL", "https://api.openai.com/v1/chat/completions"
        ),
        "api_key": os.environ.get("LLM_API_KEY", ""),
        "brain_cost_per_call": float(
            os.environ.get("BRAIN_COST_PER_CALL", "0.01")
        ),
        # Prometheus / Nervous System
        "prometheus_url": os.environ.get(
            "PROMETHEUS_URL", "http://prometheus:9090"
        ),
        # OPA / Immune System
        "opa_url": os.environ.get("OPA_URL", "http://opa:8181"),
        "opa_policy_path": os.environ.get("OPA_POLICY_PATH", "lsaas/evolution"),
        # Energy defaults
        "default_energy_budget": float(
            os.environ.get("DEFAULT_ENERGY_BUDGET", "100.0")
        ),
        "default_warning_threshold_percent": float(
            os.environ.get("DEFAULT_WARNING_THRESHOLD_PERCENT", "20.0")
        ),
        # Reconcile interval
        "reconcile_interval": int(
            os.environ.get("RECONCILE_INTERVAL", "60")
        ),
        # Log level
        "log_level": os.environ.get("LOG_LEVEL", "INFO"),
    }


# ---------------------------------------------------------------------------
# Component initialization
# ---------------------------------------------------------------------------

# Module-level singleton — initialized on first kopf handler invocation
_controller = None  # type: Optional[MetaController]
_config = None  # type: Optional[Dict[str, Any]]


def _get_controller():
    # type: () -> MetaController
    """Lazy-initialize and return the MetaController singleton."""
    global _controller, _config

    if _controller is not None:
        return _controller

    _config = _get_config()

    # Configure logging
    log_level = getattr(logging, _config["log_level"].upper(), logging.INFO)
    logging.basicConfig(level=log_level)

    logger.info("Initializing LSaaS Meta Controller components...")

    # --- Brain (cognitive layer) ---
    use_local = _config["api_key"] == ""
    brain = BrainService(
        llm_client=None,
        config={
            "llm_url": _config["llm_url"],
            "llm_model": _config["llm_model"],
            "api_key": _config["api_key"],
            "brain_cost_per_call": _config["brain_cost_per_call"],
        },
        use_local_fallback=use_local,
    )

    # --- Body (structural layer) ---
    body = BodyManager(
        k8s_client=None,
        namespace="default",
        use_local_fallback=True,
    )

    # --- Nervous System (observation layer) ---
    nervous = NervousSystem(
        prometheus_url=_config["prometheus_url"],
        use_local_fallback=True,
    )

    # --- Immune System (constraint engine) ---
    immune = ImmuneSystem(
        opa_url=_config["opa_url"],
        policy_path=_config["opa_policy_path"],
        use_local_fallback=use_local,
    )

    # --- Energy Manager ---
    energy = EnergyManager()

    # --- Evolution History ---
    history = EvolutionHistoryManager()

    # --- Differentiation components ---
    blueprint = GeneticBlueprint()
    lifecycle = LifecycleManager(history_manager=history)
    differentiation_engine = DifferentiationEngine(
        brain=brain,
        body=body,
        immune=immune,
        energy=energy,
        genetic_blueprint=blueprint,
        lifecycle=lifecycle,
    )

    # --- Wire into MetaController ---
    _controller = MetaController(
        brain=brain,
        body=body,
        nervous=nervous,
        immune=immune,
        energy=energy,
        history=history,
        differentiation_engine=differentiation_engine,
        lifecycle=lifecycle,
    )

    logger.info("LSaaS Meta Controller initialized successfully.")
    return _controller


# ---------------------------------------------------------------------------
# Kill Switch helper
# ---------------------------------------------------------------------------


def _is_kill_switch_active(spec, annotations):
    # type: (Dict[str, Any], Dict[str, Any]) -> bool
    """Check if the kill switch should be activated.

    Kill switch triggers:
    1. spec.killSwitch.enabled is False (operator disabled)
    2. Annotation lsaas.io/kill-switch is "true"
    """
    ks = spec.get("killSwitch", {})
    if not ks.get("enabled", True):
        return True
    if annotations.get("lsaas.io/kill-switch", "").lower() == "true":
        return True
    return False


# ---------------------------------------------------------------------------
# kopf handlers for LivingService CRD
# ---------------------------------------------------------------------------


@kopf.on.create("lsaas.io", "v1alpha1", "livingservices")
async def on_create(spec, meta, status, namespace, name, **kwargs):
    # type: (Dict, Dict, Dict, str, str, Any) -> Dict[str, Any]
    """Handle LivingService creation.

    Initializes the energy budget, sets Stem phase, and starts differentiation.
    """
    logger.info("LivingService created: %s/%s", namespace, name)
    controller = _get_controller()

    living_service = {
        "metadata": {"name": name, "namespace": namespace},
        "spec": spec,
        "status": status or {},
    }

    # Check kill switch
    annotations = meta.get("annotations", {}) if meta else {}
    if _is_kill_switch_active(spec, annotations):
        await controller.handle_kill_switch(name)
        return {"phase": "Stopped", "message": "Kill switch active on creation."}

    # Register service in lifecycle manager (Stem phase)
    if controller.lifecycle is not None:
        controller.lifecycle.register_service(name)

    # Build living_service dict with purpose and energy for differentiation
    purpose = spec.get("purpose", "")
    energy_spec = spec.get("energy", {})
    living_service["name"] = name
    living_service["purpose"] = purpose
    living_service["namespace"] = namespace
    living_service["energy_remaining"] = energy_spec.get("totalBudget", 100.0)
    living_service["energy_consumed"] = 0.0
    living_service["energy_total"] = energy_spec.get("totalBudget", 100.0)

    result = await controller.reconcile(living_service)
    return {
        "phase": result.get("phase", "Stem"),
        "message": "Initial reconcile completed.",
        "currentLifecyclePhase": result.get("phase", "Stem"),
    }


@kopf.on.update("lsaas.io", "v1alpha1", "livingservices")
async def on_update(spec, meta, status, namespace, name, **kwargs):
    # type: (Dict, Dict, Dict, str, str, Any) -> Dict[str, Any]
    """Handle LivingService updates.

    Re-runs the reconcile cycle with the updated spec.
    """
    logger.info("LivingService updated: %s/%s", namespace, name)
    controller = _get_controller()

    living_service = {
        "metadata": {"name": name, "namespace": namespace},
        "spec": spec,
        "status": status or {},
    }

    # Check kill switch
    annotations = meta.get("annotations", {}) if meta else {}
    if _is_kill_switch_active(spec, annotations):
        await controller.handle_kill_switch(name)
        return {"phase": "Stopped", "message": "Kill switch activated on update."}

    result = await controller.reconcile(living_service)
    return {
        "phase": result.get("phase", "Healthy"),
        "message": "Update reconcile completed.",
    }


@kopf.on.timer("lsaas.io", "v1alpha1", "livingservices", interval=60)
async def on_timer(spec, meta, status, namespace, name, **kwargs):
    # type: (Dict, Dict, Dict, str, str, Any) -> Dict[str, Any]
    """Periodic reconcile for LivingService.

    Runs the control loop on a timer. Interval is lifecycle-aware:
    - Infant: 30 seconds (frequent monitoring)
    - Adult: 60 seconds (normal monitoring)
    """
    controller = _get_controller()

    living_service = {
        "metadata": {"name": name, "namespace": namespace},
        "spec": spec,
        "status": status or {},
        "name": name,
        "purpose": spec.get("purpose", ""),
        "namespace": namespace,
    }

    # Add energy info
    energy_spec = spec.get("energy", {})
    living_service["energy_remaining"] = energy_spec.get("totalBudget", 100.0)
    living_service["energy_consumed"] = 0.0
    living_service["energy_total"] = energy_spec.get("totalBudget", 100.0)

    # Check kill switch
    annotations = meta.get("annotations", {}) if meta else {}
    if _is_kill_switch_active(spec, annotations):
        await controller.handle_kill_switch(name)
        return {"phase": "Stopped"}

    result = await controller.reconcile(living_service)

    # Update lifecycle phase in status
    phase = result.get("phase", "Healthy")
    response = {"phase": phase}
    if controller.lifecycle is not None:
        response["currentLifecyclePhase"] = controller.lifecycle.get_phase(name).value

    return response
