"""Tests for K8sResourceBuilder."""

from __future__ import annotations

import pytest

from src.differentiation.genetic_blueprint import GeneticBlueprint
from src.differentiation.plan import DifferentiationPlan
from src.differentiation.resource_builder import K8sResourceBuilder


def _default_plan(**overrides):
    defaults = dict(
        purpose="test API",
        container_image="test-app:latest",
        container_port=8080,
    )
    defaults.update(overrides)
    return DifferentiationPlan(**defaults)


class TestBuildDeployment:
    def test_basic_deployment_structure(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        dep = builder.build_deployment("svc-1", "default", _default_plan())
        assert dep["apiVersion"] == "apps/v1"
        assert dep["kind"] == "Deployment"
        assert dep["metadata"]["name"] == "svc-1"
        assert dep["metadata"]["namespace"] == "default"

    def test_container_image_from_plan(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        dep = builder.build_deployment(
            "svc-1", "default",
            _default_plan(container_image="my-app:v2"),
        )
        container = dep["spec"]["template"]["spec"]["containers"][0]
        assert container["image"] == "my-app:v2"

    def test_resource_limits_from_blueprint(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        dep = builder.build_deployment("svc-1", "default", _default_plan())
        container = dep["spec"]["template"]["spec"]["containers"][0]
        assert container["resources"]["requests"]["cpu"] == "100m"
        assert container["resources"]["limits"]["memory"] == "512Mi"

    def test_resource_overrides_from_plan(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        plan = _default_plan(resource_overrides={"cpu_limit": "1000m"})
        dep = builder.build_deployment("svc-1", "default", plan)
        container = dep["spec"]["template"]["spec"]["containers"][0]
        assert container["resources"]["limits"]["cpu"] == "1000m"
        # Non-overridden values stay from blueprint
        assert container["resources"]["requests"]["cpu"] == "100m"

    def test_environment_variables(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        plan = _default_plan(environment_variables={"DB_HOST": "localhost"})
        dep = builder.build_deployment("svc-1", "default", plan)
        container = dep["spec"]["template"]["spec"]["containers"][0]
        assert {"name": "DB_HOST", "value": "localhost"} in container["env"]

    def test_security_context_from_blueprint(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        dep = builder.build_deployment("svc-1", "default", _default_plan())
        container = dep["spec"]["template"]["spec"]["containers"][0]
        assert container["securityContext"]["runAsNonRoot"] is True

    def test_probes_from_blueprint(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        dep = builder.build_deployment("svc-1", "default", _default_plan())
        container = dep["spec"]["template"]["spec"]["containers"][0]
        assert container["livenessProbe"]["httpGet"]["path"] == "/health"
        assert container["readinessProbe"]["httpGet"]["path"] == "/health"

    def test_prometheus_annotations(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        dep = builder.build_deployment("svc-1", "default", _default_plan())
        annotations = dep["spec"]["template"]["metadata"]["annotations"]
        assert annotations["prometheus.io/scrape"] == "true"

    def test_labels_include_app_name(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        dep = builder.build_deployment("svc-1", "default", _default_plan())
        labels = dep["metadata"]["labels"]
        assert labels["app"] == "svc-1"
        assert labels["managed-by"] == "lsaas"


class TestBuildService:
    def test_basic_service_structure(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        svc = builder.build_service("svc-1", "default", _default_plan())
        assert svc["kind"] == "Service"
        assert svc["spec"]["type"] == "ClusterIP"
        assert svc["spec"]["ports"][0]["port"] == 8080

    def test_custom_port(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        svc = builder.build_service(
            "svc-1", "default",
            _default_plan(container_port=3000),
        )
        assert svc["spec"]["ports"][0]["port"] == 3000


class TestBuildConfigMap:
    def test_returns_none_when_no_config_data(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        cm = builder.build_configmap("svc-1", "default", _default_plan())
        assert cm is None

    def test_creates_configmap_with_data(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        plan = _default_plan(config_data={"key": "value"})
        cm = builder.build_configmap("svc-1", "default", plan)
        assert cm is not None
        assert cm["kind"] == "ConfigMap"
        assert cm["data"]["key"] == "value"
        assert cm["metadata"]["name"] == "svc-1-config"


class TestBuildAll:
    def test_returns_deployment_and_service(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        manifests = builder.build_all("svc-1", "default", _default_plan())
        kinds = [m["kind"] for m in manifests]
        assert "Deployment" in kinds
        assert "Service" in kinds

    def test_includes_configmap_when_config_data(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        plan = _default_plan(config_data={"k": "v"})
        manifests = builder.build_all("svc-1", "default", plan)
        kinds = [m["kind"] for m in manifests]
        assert "ConfigMap" in kinds

    def test_no_configmap_when_empty_config(self):
        builder = K8sResourceBuilder(GeneticBlueprint())
        manifests = builder.build_all("svc-1", "default", _default_plan())
        kinds = [m["kind"] for m in manifests]
        assert "ConfigMap" not in kinds
