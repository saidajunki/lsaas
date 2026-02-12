"""K8s リソースビルダー: 遺伝子と分化要素をマージして K8s マニフェストを生成する。

Requirements: 3.3, 4.1
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from src.differentiation.genetic_blueprint import GeneticBlueprint
from src.differentiation.plan import DifferentiationPlan


class K8sResourceBuilder:
    """遺伝子（GeneticBlueprint）と分化要素（DifferentiationPlan）を
    マージして K8s マニフェストを生成する。"""

    def __init__(self, genetic_blueprint: GeneticBlueprint) -> None:
        self.blueprint = genetic_blueprint

    def build_deployment(
        self, name: str, namespace: str, plan: DifferentiationPlan
    ) -> dict:
        """Deployment マニフェストを生成する。

        遺伝子の共通構造（リソース制限、セキュリティ、プローブ等）に
        分化要素（イメージ、環境変数、リソース上書き）をマージする。
        """
        bp = self.blueprint

        # リソース制限: 遺伝子ベース + 分化の上書き
        resources = {
            "requests": {
                "cpu": bp.resource_limits.cpu_request,
                "memory": bp.resource_limits.memory_request,
            },
            "limits": {
                "cpu": bp.resource_limits.cpu_limit,
                "memory": bp.resource_limits.memory_limit,
            },
        }
        if plan.resource_overrides:
            for key, val in plan.resource_overrides.items():
                if key == "cpu_request":
                    resources["requests"]["cpu"] = val
                elif key == "cpu_limit":
                    resources["limits"]["cpu"] = val
                elif key == "memory_request":
                    resources["requests"]["memory"] = val
                elif key == "memory_limit":
                    resources["limits"]["memory"] = val

        # 環境変数
        env_vars = [
            {"name": k, "value": v}
            for k, v in plan.environment_variables.items()
        ]

        # セキュリティコンテキスト
        security_ctx = {
            "runAsNonRoot": bp.security_context.run_as_non_root,
            "readOnlyRootFilesystem": bp.security_context.read_only_root_filesystem,
            "allowPrivilegeEscalation": bp.security_context.allow_privilege_escalation,
        }

        # プローブ
        liveness = {
            "httpGet": {
                "path": bp.liveness_probe.path,
                "port": bp.liveness_probe.port,
            },
            "initialDelaySeconds": bp.liveness_probe.initial_delay_seconds,
            "periodSeconds": bp.liveness_probe.period_seconds,
        }
        readiness = {
            "httpGet": {
                "path": bp.readiness_probe.path,
                "port": bp.readiness_probe.port,
            },
            "initialDelaySeconds": bp.readiness_probe.initial_delay_seconds,
            "periodSeconds": bp.readiness_probe.period_seconds,
        }

        # ラベル
        labels = copy.deepcopy(bp.labels)
        labels["app"] = name

        # Prometheus annotations
        annotations = {}
        if bp.monitoring.prometheus_scrape:
            annotations["prometheus.io/scrape"] = "true"
            annotations["prometheus.io/port"] = str(bp.monitoring.prometheus_port)
            annotations["prometheus.io/path"] = bp.monitoring.prometheus_path

        deployment = {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {
                "name": name,
                "namespace": namespace,
                "labels": labels,
            },
            "spec": {
                "replicas": bp.replicas,
                "selector": {"matchLabels": {"app": name}},
                "template": {
                    "metadata": {
                        "labels": labels,
                        "annotations": annotations,
                    },
                    "spec": {
                        "containers": [
                            {
                                "name": name,
                                "image": plan.container_image,
                                "ports": [
                                    {"containerPort": plan.container_port}
                                ],
                                "env": env_vars,
                                "resources": resources,
                                "securityContext": security_ctx,
                                "livenessProbe": liveness,
                                "readinessProbe": readiness,
                            }
                        ],
                    },
                },
            },
        }
        return deployment

    def build_service(
        self, name: str, namespace: str, plan: DifferentiationPlan
    ) -> dict:
        """Service マニフェストを生成する。"""
        labels = copy.deepcopy(self.blueprint.labels)
        labels["app"] = name

        return {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": {
                "name": name,
                "namespace": namespace,
                "labels": labels,
            },
            "spec": {
                "type": self.blueprint.service_type,
                "selector": {"app": name},
                "ports": [
                    {
                        "port": plan.container_port,
                        "targetPort": plan.container_port,
                        "protocol": "TCP",
                    }
                ],
            },
        }

    def build_configmap(
        self, name: str, namespace: str, plan: DifferentiationPlan
    ) -> Optional[dict]:
        """ConfigMap マニフェストを生成する（config_data がある場合のみ）。"""
        if not plan.config_data:
            return None

        return {
            "apiVersion": "v1",
            "kind": "ConfigMap",
            "metadata": {
                "name": "{}-config".format(name),
                "namespace": namespace,
                "labels": {"app": name},
            },
            "data": copy.deepcopy(plan.config_data),
        }

    def build_all(
        self, name: str, namespace: str, plan: DifferentiationPlan
    ) -> List[dict]:
        """全リソースマニフェストを生成する。"""
        manifests = [
            self.build_deployment(name, namespace, plan),
            self.build_service(name, namespace, plan),
        ]
        cm = self.build_configmap(name, namespace, plan)
        if cm is not None:
            manifests.append(cm)
        return manifests
