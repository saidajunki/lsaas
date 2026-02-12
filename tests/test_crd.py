"""Property-based tests for CRD validation.

**Validates: Requirements 1.2, 1.5**

Property 1: CRD バリデーション
For any LivingService resource, validation succeeds when all required fields
are present and valid, and fails when any required field is missing.
The phase field is always one of Healthy / Evolving / Degraded / Stopped.
"""

from hypothesis import given, settings, assume
from hypothesis import strategies as st

from src.crd_validator import (
    validate_living_service,
    VALID_PHASES,
    VALID_PURPOSE_MODELS,
)


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

evolution_level_list = st.lists(
    st.sampled_from([
        "scaleChange", "cacheAdjustment", "retryOptimization",
        "concurrencyAdjustment", "dependencyUpdate", "schemaChange",
        "minorArchChange", "iamExpansion", "dataEgress",
        "costSpikeChange", "securityBoundaryChange",
    ]),
    min_size=1,
    max_size=4,
)


@st.composite
def valid_living_service_specs(draw):
    """Generate a fully valid LivingService resource dict."""
    return {
        "spec": {
            "purpose": draw(st.text(min_size=1, max_size=100)),
            "purposeModel": draw(st.sampled_from(list(VALID_PURPOSE_MODELS))),
            "immune": {
                "opaEndpoint": "http://opa:8181",
                "policyPath": "lsaas/evolution",
                "evolutionLevels": {
                    "level1": draw(evolution_level_list),
                    "level2": draw(evolution_level_list),
                    "level3": draw(evolution_level_list),
                },
            },
            "energy": {
                "totalBudget": draw(
                    st.floats(min_value=0.0, max_value=1e6,
                              allow_nan=False, allow_infinity=False)
                ),
                "warningThresholdPercent": draw(
                    st.floats(min_value=0.0, max_value=100.0,
                              allow_nan=False, allow_infinity=False)
                ),
            },
            "killSwitch": {
                "enabled": draw(st.booleans()),
                "triggerConditions": draw(
                    st.lists(st.text(min_size=1, max_size=30), max_size=3)
                ),
            },
        },
    }


@st.composite
def valid_living_service_with_status(draw):
    """Generate a valid LivingService with an optional valid status."""
    resource = draw(valid_living_service_specs())
    if draw(st.booleans()):
        resource["status"] = {
            "phase": draw(st.sampled_from(list(VALID_PHASES))),
            "evolutionCount": draw(st.integers(min_value=0, max_value=1000)),
        }
    return resource


# Required spec-level field names and how to remove them
REQUIRED_SPEC_FIELDS = ["purpose", "purposeModel", "immune", "energy", "killSwitch"]

# Required nested fields: (parent_key, child_key)
REQUIRED_NESTED_FIELDS = [
    ("immune", "evolutionLevels"),
    ("energy", "totalBudget"),
    ("killSwitch", "enabled"),
]

# Required evolution level keys
REQUIRED_LEVEL_KEYS = ["level1", "level2", "level3"]


# ---------------------------------------------------------------------------
# Property 1: CRD バリデーション
# **Validates: Requirements 1.2, 1.5**
# ---------------------------------------------------------------------------

class TestCRDValidation:
    """Property 1: CRD バリデーション

    For any LivingService resource, validation succeeds when all required
    fields are present, and fails when any required field is missing.
    """

    @given(resource=valid_living_service_with_status())
    @settings(max_examples=100)
    def test_valid_resource_passes(self, resource):
        """**Validates: Requirements 1.2**

        A fully valid LivingService resource always passes validation.
        """
        is_valid, errors = validate_living_service(resource)
        assert is_valid, "Expected valid but got errors: %s" % errors
        assert errors == []

    @given(
        resource=valid_living_service_specs(),
        field_to_remove=st.sampled_from(REQUIRED_SPEC_FIELDS),
    )
    @settings(max_examples=100)
    def test_missing_required_spec_field_fails(self, resource, field_to_remove):
        """**Validates: Requirements 1.2**

        Removing any required top-level spec field causes validation failure.
        """
        del resource["spec"][field_to_remove]
        is_valid, errors = validate_living_service(resource)
        assert not is_valid
        assert len(errors) > 0

    @given(resource=valid_living_service_specs())
    @settings(max_examples=100)
    def test_missing_spec_entirely_fails(self, resource):
        """**Validates: Requirements 1.2**

        A resource without 'spec' always fails validation.
        """
        del resource["spec"]
        is_valid, errors = validate_living_service(resource)
        assert not is_valid
        assert any("spec" in e for e in errors)

    @given(resource=valid_living_service_specs())
    @settings(max_examples=100)
    def test_missing_evolution_levels_fails(self, resource):
        """**Validates: Requirements 1.2**

        Missing immune.evolutionLevels causes validation failure.
        """
        del resource["spec"]["immune"]["evolutionLevels"]
        is_valid, errors = validate_living_service(resource)
        assert not is_valid

    @given(
        resource=valid_living_service_specs(),
        level_key=st.sampled_from(REQUIRED_LEVEL_KEYS),
    )
    @settings(max_examples=100)
    def test_missing_individual_level_fails(self, resource, level_key):
        """**Validates: Requirements 1.2**

        Missing any individual evolution level key causes validation failure.
        """
        del resource["spec"]["immune"]["evolutionLevels"][level_key]
        is_valid, errors = validate_living_service(resource)
        assert not is_valid

    @given(resource=valid_living_service_specs())
    @settings(max_examples=100)
    def test_missing_total_budget_fails(self, resource):
        """**Validates: Requirements 1.2**

        Missing energy.totalBudget causes validation failure.
        """
        del resource["spec"]["energy"]["totalBudget"]
        is_valid, errors = validate_living_service(resource)
        assert not is_valid

    @given(resource=valid_living_service_specs())
    @settings(max_examples=100)
    def test_missing_kill_switch_enabled_fails(self, resource):
        """**Validates: Requirements 1.2**

        Missing killSwitch.enabled causes validation failure.
        """
        del resource["spec"]["killSwitch"]["enabled"]
        is_valid, errors = validate_living_service(resource)
        assert not is_valid

    @given(
        resource=valid_living_service_specs(),
        bad_phase=st.text(min_size=1, max_size=20).filter(
            lambda x: x not in VALID_PHASES
        ),
    )
    @settings(max_examples=100)
    def test_invalid_phase_fails(self, resource, bad_phase):
        """**Validates: Requirements 1.5**

        An invalid status.phase value causes validation failure.
        """
        resource["status"] = {"phase": bad_phase}
        is_valid, errors = validate_living_service(resource)
        assert not is_valid
        assert any("phase" in e for e in errors)

    @given(
        resource=valid_living_service_specs(),
        valid_phase=st.sampled_from(list(VALID_PHASES)),
    )
    @settings(max_examples=100)
    def test_valid_phase_accepted(self, resource, valid_phase):
        """**Validates: Requirements 1.5**

        A valid status.phase value is accepted.
        """
        resource["status"] = {"phase": valid_phase}
        is_valid, errors = validate_living_service(resource)
        assert is_valid, "Expected valid but got errors: %s" % errors

    @given(
        resource=valid_living_service_specs(),
        bad_model=st.text(min_size=1, max_size=20).filter(
            lambda x: x not in VALID_PURPOSE_MODELS
        ),
    )
    @settings(max_examples=100)
    def test_invalid_purpose_model_fails(self, resource, bad_model):
        """**Validates: Requirements 1.2**

        An invalid purposeModel value causes validation failure.
        """
        resource["spec"]["purposeModel"] = bad_model
        is_valid, errors = validate_living_service(resource)
        assert not is_valid
        assert any("purposeModel" in e for e in errors)
