"""分化計画（Differentiation Plan）: Brain が生成する目的特化の差別化要素。"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional
import json


@dataclass
class DifferentiationPlan:
    """Brain が生成する分化計画。

    遺伝子（GeneticBlueprint）の共通構造をベースに、
    目的に応じた差別化要素を定義する。
    """
    purpose: str
    container_image: str
    container_port: int = 8080
    environment_variables: Dict[str, str] = field(default_factory=dict)
    endpoints: List[Dict[str, str]] = field(default_factory=list)
    resource_overrides: Optional[Dict[str, str]] = None
    config_data: Dict[str, str] = field(default_factory=dict)
    estimated_energy_cost: float = 0.0
    rationale: Dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        """JSON にシリアライズする。"""
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "DifferentiationPlan":
        """JSON からデシリアライズする。"""
        data = json.loads(json_str)
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DifferentiationPlan":
        return cls(**data)
