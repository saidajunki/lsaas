"""Tests for Body Manager K8s resource creation (differentiation).

Tests create_resources(), cleanup_resources(), and check_resource_status().

Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6
"""

from __future__ import annotations

import asyncio

import pytest

from src.body.manager import BodyManager


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture
def body():
    return BodyManager(use_local_fallback=True)


def _deployment_manifest(name="test-svc"):
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": name, "namespace": "default"},
        "spec": {"replicas": 1},
    }


def _service_manifest(name="test-svc"):
    return {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": name, "namespace": "default"},
        "spec": {"type": "ClusterIP", "ports": [{"port": 8080}]},
    }


def _configmap_manifest(name="test-svc-config"):
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": name, "namespace": "default"},
        "data": {"key": "value"},
    }


# -----------------------------------------------------------------------
# create_resources tests
# -----------------------------------------------------------------------


def test_create_resources_success(body):
    manifests = [_deployment_manifest(), _service_manifest()]
    result = _run(body.create_resources(manifests, "default"))
    assert result["success"] is True
    assert len(result["created"]) == 2


def test_create_resources_records_kind_and_name(body):
    manifests = [_deployment_manifest("my-app")]
    result = _run(body.create_resources(manifests, "default"))
    assert result["created"][0]["kind"] == "Deployment"
    assert result["created"][0]["name"] == "my-app"


def test_create_resources_with_configmap(body):
    manifests = [
        _deployment_manifest(),
        _service_manifest(),
        _configmap_manifest(),
    ]
    result = _run(body.create_resources(manifests, "default"))
    assert result["success"] is True
    assert len(result["created"]) == 3


# -----------------------------------------------------------------------
# Rollback on failure tests
# -----------------------------------------------------------------------


def test_create_resources_rollback_on_failure(body):
    """If one resource fails, previously created ones should be cleaned up."""
    good = _deployment_manifest("good-svc")
    bad = {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {
            "name": "bad-svc",
            "namespace": "default",
            "annotations": {"lsaas.io/simulate-failure": "true"},
        },
    }
    result = _run(body.create_resources([good, bad], "default"))
    assert result["success"] is False
    assert "error" in result
    assert len(result["created"]) == 0


def test_rollback_cleans_up_created_resources(body):
    """After rollback, the created resources should be gone."""
    good = _deployment_manifest("rollback-test")
    bad = {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {
            "name": "fail-svc",
            "namespace": "default",
            "annotations": {"lsaas.io/simulate-failure": "true"},
        },
    }
    _run(body.create_resources([good, bad], "default"))
    status = _run(body.check_resource_status("rollback-test", "default"))
    # The deployment should have been cleaned up
    assert status["status"] == "NotFound" or len(status["resources"]) == 0


# -----------------------------------------------------------------------
# cleanup_resources tests
# -----------------------------------------------------------------------


def test_cleanup_resources_removes_all(body):
    manifests = [_deployment_manifest("cleanup-test"), _service_manifest("cleanup-test")]
    _run(body.create_resources(manifests, "default"))

    refs = [
        {"kind": "Deployment", "name": "cleanup-test", "namespace": "default"},
        {"kind": "Service", "name": "cleanup-test", "namespace": "default"},
    ]
    result = _run(body.cleanup_resources(refs, "default"))
    assert result["success"] is True
    assert len(result["cleaned"]) == 2


def test_cleanup_nonexistent_resources_succeeds(body):
    """Cleaning up resources that don't exist should not fail."""
    refs = [{"kind": "Deployment", "name": "nonexistent", "namespace": "default"}]
    result = _run(body.cleanup_resources(refs, "default"))
    assert result["success"] is True


# -----------------------------------------------------------------------
# check_resource_status tests
# -----------------------------------------------------------------------


def test_check_status_after_creation(body):
    manifests = [_deployment_manifest("status-test"), _service_manifest("status-test")]
    _run(body.create_resources(manifests, "default"))
    status = _run(body.check_resource_status("status-test", "default"))
    assert status["status"] == "Running"
    assert len(status["resources"]) >= 2


def test_check_status_not_found(body):
    status = _run(body.check_resource_status("nonexistent", "default"))
    assert status["status"] == "NotFound"


def test_check_status_returns_per_resource_details(body):
    manifests = [_deployment_manifest("detail-test")]
    _run(body.create_resources(manifests, "default"))
    status = _run(body.check_resource_status("detail-test", "default"))
    for res in status["resources"]:
        assert "kind" in res
        assert "name" in res
        assert "status" in res


# -----------------------------------------------------------------------
# Empty manifests
# -----------------------------------------------------------------------


def test_create_empty_manifests_succeeds(body):
    result = _run(body.create_resources([], "default"))
    assert result["success"] is True
    assert len(result["created"]) == 0
