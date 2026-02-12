"""Core data models for LSaaS (Life-like Service as a Service)."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional
import json


class ServicePhase(Enum):
    HEALTHY = "Healthy"
    EVOLVING = "Evolving"
    DEGRADED = "Degraded"
    STOPPED = "Stopped"


class EvolutionLevel(Enum):
    AUTO_APPROVE = 1
    REQUIRE_APPROVAL = 2
    AUTO_DENY = 3


class ChangeType(Enum):
    SCALE_CHANGE = "scaleChange"
    CACHE_ADJUSTMENT = "cacheAdjustment"
    RETRY_OPTIMIZATION = "retryOptimization"
    CONCURRENCY_ADJUSTMENT = "concurrencyAdjustment"
    DEPENDENCY_UPDATE = "dependencyUpdate"
    SCHEMA_CHANGE = "schemaChange"
    MINOR_ARCH_CHANGE = "minorArchChange"
    IAM_EXPANSION = "iamExpansion"
    DATA_EGRESS = "dataEgress"
    COST_SPIKE_CHANGE = "costSpikeChange"
    SECURITY_BOUNDARY_CHANGE = "securityBoundaryChange"


class LifecyclePhase(Enum):
    """Living Service のライフサイクルフェーズ。"""
    STEM = "Stem"
    EMBRYO = "Embryo"
    INFANT = "Infant"
    ADULT = "Adult"


@dataclass
class ResourceLimits:
    """K8s リソース制限の定義。"""
    cpu_request: str = "100m"
    cpu_limit: str = "500m"
    memory_request: str = "128Mi"
    memory_limit: str = "512Mi"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ResourceLimits":
        return cls(**data)


@dataclass
class ProbeConfig:
    """K8s ヘルスチェックプローブの設定。"""
    path: str = "/health"
    port: int = 8080
    initial_delay_seconds: int = 10
    period_seconds: int = 15

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ProbeConfig":
        return cls(**data)



@dataclass
class EvolutionEntry:
    id: str
    timestamp: str
    change_type: str
    evolution_level: int
    proposal_ref: str
    before_snapshot: dict
    after_snapshot: dict
    trigger: dict
    energy_cost: float
    result: str  # "success" | "failed" | "rejected"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "EvolutionEntry":
        return cls(**data)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "EvolutionEntry":
        data = json.loads(json_str)
        return cls.from_dict(data)


@dataclass
class EnergyBreakdown:
    brain: float = 0.0
    body: float = 0.0
    nervous: float = 0.0

    def total_consumed(self) -> float:
        return self.brain + self.body + self.nervous

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "EnergyBreakdown":
        return cls(**data)


@dataclass
class EnergyBudget:
    total: float
    consumed: float
    remaining: float
    breakdown: EnergyBreakdown
    warning_threshold_percent: float = 20.0

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "EnergyBudget":
        data = json.loads(json_str)
        data["breakdown"] = EnergyBreakdown(**data["breakdown"])
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "EnergyBudget":
        data = dict(data)  # avoid mutating the original
        data["breakdown"] = EnergyBreakdown(**data["breakdown"])
        return cls(**data)

    def can_afford(self, cost: float) -> bool:
        return self.remaining >= cost

    def is_low_energy(self) -> bool:
        if self.total == 0:
            return True
        return (self.remaining / self.total * 100) < self.warning_threshold_percent


@dataclass
class StructuralState:
    resources: dict
    metadata: dict
    timestamp: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "StructuralState":
        data = json.loads(json_str)
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "StructuralState":
        return cls(**data)


@dataclass
class PolicyViolation:
    policy_name: str
    proposal_detail: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "PolicyViolation":
        return cls(**data)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "PolicyViolation":
        data = json.loads(json_str)
        return cls.from_dict(data)


@dataclass
class PolicyDecision:
    allowed: bool
    evolution_level_override: int | None
    checked_policies: list[dict]
    violations: list[PolicyViolation]

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "evolution_level_override": self.evolution_level_override,
            "checked_policies": self.checked_policies,
            "violations": [v.to_dict() for v in self.violations],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PolicyDecision":
        data = dict(data)  # avoid mutating the original
        data["violations"] = [
            PolicyViolation.from_dict(v) for v in data["violations"]
        ]
        return cls(**data)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "PolicyDecision":
        data = json.loads(json_str)
        return cls.from_dict(data)
