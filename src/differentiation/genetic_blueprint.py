"""遺伝子設計図（Genetic Blueprint）: 全サービス共通の基本構造テンプレート。"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Optional
import json

from src.models import ResourceLimits, ProbeConfig


@dataclass
class SecurityContext:
    """K8s セキュリティコンテキスト。"""
    run_as_non_root: bool = True
    read_only_root_filesystem: bool = True
    allow_privilege_escalation: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SecurityContext":
        return cls(**data)


@dataclass
class MonitoringConfig:
    """Prometheus 監視設定。"""
    prometheus_scrape: bool = True
    prometheus_port: int = 8080
    prometheus_path: str = "/metrics"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "MonitoringConfig":
        return cls(**data)


@dataclass
class GeneticBlueprint:
    """全サービス共通の基本構造テンプレート（遺伝子）。

    生物の DNA のように、あらゆる Living Service に共通して必要な
    基本構造（リソース制限、セキュリティ、プローブ、監視等）を定義する。
    """
    version: str = "v1"
    resource_limits: ResourceLimits = field(default_factory=ResourceLimits)
    liveness_probe: ProbeConfig = field(default_factory=ProbeConfig)
    readiness_probe: ProbeConfig = field(default_factory=ProbeConfig)
    security_context: SecurityContext = field(default_factory=SecurityContext)
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    replicas: int = 1
    service_type: str = "ClusterIP"
    labels: Dict[str, str] = field(default_factory=lambda: {
        "managed-by": "lsaas",
        "part-of": "living-service",
    })

    def to_json(self) -> str:
        """JSON にシリアライズする。"""
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "GeneticBlueprint":
        """JSON からデシリアライズする。"""
        data = json.loads(json_str)
        data["resource_limits"] = ResourceLimits(**data.get("resource_limits", {}))
        data["liveness_probe"] = ProbeConfig(**data.get("liveness_probe", {}))
        data["readiness_probe"] = ProbeConfig(**data.get("readiness_probe", {}))
        data["security_context"] = SecurityContext(**data.get("security_context", {}))
        data["monitoring"] = MonitoringConfig(**data.get("monitoring", {}))
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "GeneticBlueprint":
        data = dict(data)
        data["resource_limits"] = ResourceLimits(**data.get("resource_limits", {}))
        data["liveness_probe"] = ProbeConfig(**data.get("liveness_probe", {}))
        data["readiness_probe"] = ProbeConfig(**data.get("readiness_probe", {}))
        data["security_context"] = SecurityContext(**data.get("security_context", {}))
        data["monitoring"] = MonitoringConfig(**data.get("monitoring", {}))
        return cls(**data)
