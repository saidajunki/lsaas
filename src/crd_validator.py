"""CRD schema validation for LivingService resources.

Validates LivingService resource dicts against the CRD schema
without requiring a Kubernetes cluster.
"""

from __future__ import annotations

from typing import List, Tuple

# Valid values for enum fields
VALID_PHASES = ("Healthy", "Evolving", "Degraded", "Stopped")
VALID_PURPOSE_MODELS = ("Fixed", "Plastic")


def validate_living_service(resource):
    # type: (dict) -> Tuple[bool, List[str]]
    """Validate a LivingService resource dict against the CRD schema.

    Returns (is_valid, errors) where errors is a list of validation
    error messages. An empty list means the resource is valid.
    """
    errors = []

    spec = resource.get("spec")
    if spec is None:
        errors.append("'spec' is required")
        return False, errors

    if not isinstance(spec, dict):
        errors.append("'spec' must be an object")
        return False, errors

    # --- Required top-level spec fields ---
    _check_required_string(spec, "purpose", errors)
    _check_enum_field(spec, "purposeModel", VALID_PURPOSE_MODELS, errors, required=True)
    _check_required_object(spec, "immune", errors)
    _check_required_object(spec, "energy", errors)
    _check_required_object(spec, "killSwitch", errors)

    # --- immune.evolutionLevels ---
    immune = spec.get("immune")
    if isinstance(immune, dict):
        evl = immune.get("evolutionLevels")
        if evl is None:
            errors.append("'spec.immune.evolutionLevels' is required")
        elif isinstance(evl, dict):
            for lvl in ("level1", "level2", "level3"):
                val = evl.get(lvl)
                if val is None:
                    errors.append(
                        "'spec.immune.evolutionLevels.%s' is required" % lvl
                    )
                elif not isinstance(val, list):
                    errors.append(
                        "'spec.immune.evolutionLevels.%s' must be an array" % lvl
                    )
        else:
            errors.append("'spec.immune.evolutionLevels' must be an object")

    # --- energy.totalBudget ---
    energy = spec.get("energy")
    if isinstance(energy, dict):
        tb = energy.get("totalBudget")
        if tb is None:
            errors.append("'spec.energy.totalBudget' is required")
        elif not isinstance(tb, (int, float)):
            errors.append("'spec.energy.totalBudget' must be a number")

    # --- killSwitch.enabled ---
    ks = spec.get("killSwitch")
    if isinstance(ks, dict):
        enabled = ks.get("enabled")
        if enabled is None:
            errors.append("'spec.killSwitch.enabled' is required")
        elif not isinstance(enabled, bool):
            errors.append("'spec.killSwitch.enabled' must be a boolean")

    # --- status validation (optional, but if present must be valid) ---
    status = resource.get("status")
    if status is not None:
        if isinstance(status, dict):
            phase = status.get("phase")
            if phase is not None and phase not in VALID_PHASES:
                errors.append(
                    "'status.phase' must be one of %s, got '%s'"
                    % (VALID_PHASES, phase)
                )
        else:
            errors.append("'status' must be an object")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _check_required_string(obj, field, errors):
    # type: (dict, str, List[str]) -> None
    val = obj.get(field)
    if val is None:
        errors.append("'spec.%s' is required" % field)
    elif not isinstance(val, str):
        errors.append("'spec.%s' must be a string" % field)


def _check_required_object(obj, field, errors):
    # type: (dict, str, List[str]) -> None
    val = obj.get(field)
    if val is None:
        errors.append("'spec.%s' is required" % field)
    elif not isinstance(val, dict):
        errors.append("'spec.%s' must be an object" % field)


def _check_enum_field(obj, field, allowed, errors, required=False):
    # type: (dict, str, tuple, List[str], bool) -> None
    val = obj.get(field)
    if val is None:
        if required:
            errors.append("'spec.%s' is required" % field)
    elif val not in allowed:
        errors.append(
            "'spec.%s' must be one of %s, got '%s'" % (field, allowed, val)
        )
