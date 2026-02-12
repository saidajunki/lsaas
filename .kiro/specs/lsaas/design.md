# 設計書: LSaaS（Living System as a Service）

## 概要

LSaaS は、Kubernetes 上でサービスを「生命的存在」として管理する PoC システムである。生物アナロジーに基づく4層アーキテクチャ（Brain / Body / Nervous System / Immune System）と、それらを統合する Meta Controller により、サービスが環境メトリクスに基づいて制約内で自律的に進化する制御ループを実現する。

> 理念の詳細（幹細胞モデル、ライフサイクル、可塑性、エネルギー哲学）については #[[file:docs/philosophy.md]] を参照。

### フェーズ分け

- **フェーズ1（PoC）**: 要件 1〜8。制御ループの1周回を実現し、エネルギー管理の基本を含む
- **フェーズ2（拡張）**: 要件 9〜14。外部相談、パッケージ化、Service_Link、スナップショット、Purpose_Model

### 技術スタック

| 層 | 技術 | 言語 |
|---|---|---|
| Meta Controller / CRD Operator | Kubernetes Operator（kopf） | Python |
| Brain | LLM 統合層 | Python |
| Body | Kubernetes API / CRD | Python（kubernetes client） |
| Nervous System | OpenTelemetry + Prometheus | Python |
| Immune System | OPA（Open Policy Agent） | Rego + Python（OPA REST API） |

Python を全層で統一することで、PoC の開発速度を優先する。Kubernetes Operator は [kopf](https://kopf.readthedocs.io/) を使用する。

## アーキテクチャ

### 全体構成図

```mermaid
graph TB
    subgraph Kubernetes Cluster
        subgraph "Meta Controller (Operator)"
            MC[Meta Controller<br/>kopf operator]
        end

        subgraph "Brain Layer"
            BR[Brain Service<br/>LLM Integration]
        end

        subgraph "Body Layer"
            BD[Body Manager<br/>K8s Resource Mutator]
            SM[Structural Memory<br/>CRD Status]
        end

        subgraph "Nervous System"
            NS[Metrics Collector<br/>OpenTelemetry]
            PROM[Prometheus]
        end

        subgraph "Immune System"
            IS[Constraint Engine<br/>OPA Client]
            OPA[OPA Server<br/>Rego Policies]
        end

        subgraph "Custom Resources"
            LS[LivingService CRD]
            EH[EvolutionHistory CRD]
            EP[EvolutionProposal CRD]
        end
    end

    subgraph External
        LLM[LLM API<br/>OpenAI etc.]
        HUMAN[Human Operator]
    end

    MC -->|1. 観測要求| NS
    NS -->|メトリクス| PROM
    NS -->|2. メトリクスデータ| MC
    MC -->|3. 分析依頼| BR
    BR -->|LLM呼び出し| LLM
    BR -->|4. Evolution Proposal| MC
    MC -->|5. ポリシーチェック| IS
    IS -->|Rego評価| OPA
    IS -->|6. 許可/拒否| MC
    MC -->|7. 構造変更| BD
    BD -->|状態更新| SM
    BD -->|履歴記録| EH
    MC -->|ステータス更新| LS
    HUMAN -->|エネルギー割当/承認| LS
    MC -->|エネルギー追加提案| HUMAN
```

### 制御ループシーケンス

```mermaid
sequenceDiagram
    participant MC as Meta Controller
    participant NS as Nervous System
    participant BR as Brain
    participant IS as Immune System
    participant BD as Body
    participant EH as Evolution History

    Note over MC: Reconcile Event
    MC->>NS: メトリクス取得要求
    NS-->>MC: メトリクスデータ
    MC->>BR: 分析依頼（メトリクス + 構造記憶）
    BR-->>MC: Evolution Proposal（レベル付き）
    
    alt Level 1（自動許可）
        MC->>IS: ポリシーチェック
        IS-->>MC: 許可
        MC->>BD: 構造変更適用
        BD->>EH: 変更履歴記録
        BD-->>MC: 適用完了
    else Level 2（承認待ち）
        MC->>IS: ポリシーチェック
        IS-->>MC: 承認待ち
        MC->>MC: Proposal を保存、人間に通知
    else Level 3（自動拒否）
        MC->>IS: ポリシーチェック
        IS-->>MC: 拒否（理由付き）
        MC->>EH: 拒否履歴記録
    end
```

## コンポーネントとインターフェース

### 1. Living Service CRD（カスタムリソース定義）

Kubernetes CRD として Living Service を定義する。

```yaml
apiVersion: lsaas.io/v1alpha1
kind: LivingService
metadata:
  name: example-service
spec:
  purpose: "ユーザー認証APIの提供"
  purposeModel: Fixed  # Fixed | Plastic
  brain:
    llmProvider: openai
    llmModel: gpt-4o-mini
    analysisPromptTemplate: "default"
  body:
    targetDeployment: example-deployment
    targetNamespace: default
    managedResources:
      - kind: Deployment
        name: example-deployment
      - kind: HorizontalPodAutoscaler
        name: example-hpa
  nervous:
    metricsEndpoint: "http://prometheus:9090"
    collectionIntervalSeconds: 60
    alertThresholds:
      cpuPercent: 80
      memoryPercent: 85
      errorRatePercent: 5
      latencyP99Ms: 500
  immune:
    opaEndpoint: "http://opa:8181"
    policyPath: "lsaas/evolution"
    evolutionLevels:
      level1:
        - scaleChange
        - cacheAdjustment
        - retryOptimization
        - concurrencyAdjustment
      level2:
        - dependencyUpdate
        - schemaChange
        - minorArchChange
      level3:
        - iamExpansion
        - dataEgress
        - costSpikeChange
        - securityBoundaryChange
  energy:
    totalBudget: 100.0  # USD
    warningThresholdPercent: 20
    consumptionTracking:
      brainCostPerCall: 0.01
      bodyCostPerChange: 0.05
      nervousCostPerCollection: 0.001
  killSwitch:
    enabled: true
    triggerConditions:
      - costExceeded
      - securityBreach
status:
  phase: Healthy  # Healthy | Evolving | Degraded | Stopped
  energy:
    allocated: 100.0
    consumed: 12.5
    remaining: 87.5
    breakdown:
      brain: 5.0
      body: 6.0
      nervous: 1.5
  lastEvolutionTime: "2024-01-15T10:30:00Z"
  evolutionCount: 5
  conditions:
    - type: Ready
      status: "True"
```

### 2. Evolution Proposal CRD

Brain が生成する進化提案を表現する。

```yaml
apiVersion: lsaas.io/v1alpha1
kind: EvolutionProposal
metadata:
  name: proposal-001
  labels:
    lsaas.io/living-service: example-service
spec:
  livingServiceRef: example-service
  evolutionLevel: 1
  changeType: scaleChange
  description: "CPU使用率80%超過のため、レプリカ数を3→5に増加"
  rationale:
    metrics:
      cpuPercent: 82.3
      requestLatencyP99Ms: 450
    reasoning: "CPU使用率が閾値を超過し、レイテンシも上昇傾向。スケールアウトが適切。"
  estimatedEnergyCost: 0.05
  changes:
    - resourceKind: Deployment
      resourceName: example-deployment
      field: spec.replicas
      currentValue: "3"
      proposedValue: "5"
status:
  phase: Pending  # Pending | Approved | Applied | Rejected
  immuneDecision:
    allowed: true
    checkedPolicies:
      - name: cost-envelope
        result: pass
      - name: evolution-level
        result: pass
  appliedAt: null
```

### 3. Evolution History CRD

進化履歴を記録する。

```yaml
apiVersion: lsaas.io/v1alpha1
kind: EvolutionHistory
metadata:
  name: history-example-service
spec:
  livingServiceRef: example-service
  entries:
    - id: "ev-001"
      timestamp: "2024-01-15T10:30:00Z"
      changeType: scaleChange
      evolutionLevel: 1
      proposalRef: proposal-001
      beforeSnapshot:
        replicas: 3
      afterSnapshot:
        replicas: 5
      trigger:
        type: metric
        detail: "CPU 82.3% > threshold 80%"
      energyCost: 0.05
      result: success
```

### 4. Brain Service

```python
# brain/service.py
from dataclasses import dataclass
from typing import Optional

@dataclass
class MetricsContext:
    cpu_percent: float
    memory_percent: float
    error_rate_percent: float
    latency_p99_ms: float
    evolution_count: int
    recent_changes: list[dict]

@dataclass
class EvolutionProposal:
    evolution_level: int  # 1, 2, 3
    change_type: str
    description: str
    rationale: dict
    estimated_energy_cost: float
    changes: list[dict]

class BrainService:
    """揮発的な認知・意思決定層。永続状態を持たない。"""

    def __init__(self, llm_client, config: dict):
        self.llm_client = llm_client
        self.config = config

    async def analyze(
        self,
        metrics: MetricsContext,
        structural_memory: dict,
        energy_remaining: float,
    ) -> Optional[EvolutionProposal]:
        """メトリクスと構造記憶を分析し、進化提案を生成する。
        エネルギー残量を考慮し、実行不可能な提案は生成しない。
        """
        ...

    async def estimate_energy(
        self, request_description: str, structural_memory: dict
    ) -> dict:
        """外部要望に対するエネルギー見積もりを返す。"""
        ...

    def classify_evolution_level(self, change_type: str) -> int:
        """変更種別から進化レベルを分類する。"""
        ...
```

### 5. Body Manager

```python
# body/manager.py
from dataclasses import dataclass
import json

@dataclass
class StructuralState:
    """Body の構造状態。JSON シリアライズ/デシリアライズ可能。"""
    resources: dict  # K8s リソースの現在状態
    metadata: dict   # 変更メタデータ
    timestamp: str

    def to_json(self) -> str:
        """構造状態を JSON にシリアライズする。"""
        ...

    @classmethod
    def from_json(cls, json_str: str) -> "StructuralState":
        """JSON から構造状態をデシリアライズする。"""
        ...

class BodyManager:
    """永続構造層。Kubernetes リソースの変更と構造記憶を管理する。"""

    def __init__(self, k8s_client, namespace: str):
        self.k8s_client = k8s_client
        self.namespace = namespace

    async def apply_change(self, proposal: dict) -> dict:
        """Evolution Proposal に基づいて K8s リソースを変更する。
        失敗時はロールバックする。
        """
        ...

    async def get_structural_memory(self, living_service_name: str) -> dict:
        """Living Service の構造記憶（現在の構造状態 + メタデータ）を取得する。"""
        ...

    async def snapshot(self, living_service_name: str) -> StructuralState:
        """現在の構造状態のスナップショットを取得する。"""
        ...
```

### 6. Nervous System（メトリクス収集）

```python
# nervous/collector.py
from dataclasses import dataclass

@dataclass
class AlertEvent:
    metric_name: str
    current_value: float
    threshold: float
    severity: str  # warning | critical
    timestamp: str

class NervousSystem:
    """分散観測層。各コンポーネントからメトリクスを収集する。"""

    def __init__(self, prometheus_url: str, thresholds: dict):
        self.prometheus_url = prometheus_url
        self.thresholds = thresholds

    async def collect_metrics(self, living_service_name: str) -> dict:
        """Prometheus からメトリクスを収集する。"""
        ...

    async def check_thresholds(self, metrics: dict) -> list[AlertEvent]:
        """メトリクスが閾値を超過しているか確認する。"""
        ...

    async def report_component_status(
        self, component: str, status: str, detail: str
    ) -> None:
        """コンポーネントの状態を報告する。"""
        ...
```

### 7. Immune System（制約エンジン）

```python
# immune/engine.py
from dataclasses import dataclass

@dataclass
class PolicyDecision:
    allowed: bool
    evolution_level_override: int | None  # Brain の自己申告より厳しいレベルに上書き
    checked_policies: list[dict]
    violations: list[dict]  # 違反詳細

class ImmuneSystem:
    """制約エンジン。OPA を使用してポリシー評価を行う。"""

    def __init__(self, opa_url: str, policy_path: str):
        self.opa_url = opa_url
        self.policy_path = policy_path

    async def evaluate_proposal(
        self, proposal: dict, energy_budget: dict, evolution_config: dict
    ) -> PolicyDecision:
        """Evolution Proposal を OPA ポリシーで評価する。"""
        ...

    async def classify_evolution_level(self, change_type: str) -> int:
        """変更種別の進化レベルを独立に分類する。
        Brain の自己申告と不整合の場合、より厳しいレベルを適用。
        """
        ...

    def load_rego_policy(self, policy_content: str) -> dict:
        """Rego ポリシーを解析する。"""
        ...
```

### 8. Meta Controller（Operator）

```python
# controller/operator.py
import kopf

class MetaController:
    """4層を統合する Kubernetes Operator。"""

    def __init__(
        self,
        brain: "BrainService",
        body: "BodyManager",
        nervous: "NervousSystem",
        immune: "ImmuneSystem",
    ):
        self.brain = brain
        self.body = body
        self.nervous = nervous
        self.immune = immune

    async def reconcile(self, living_service: dict) -> dict:
        """制御ループを1サイクル実行する。
        観測 → 判断 → 制約検証 → 実行
        """
        ...

    async def handle_kill_switch(self, living_service_name: str) -> None:
        """Kill Switch を発動し、全進化プロセスを中断する。"""
        ...

    async def update_energy(
        self, living_service_name: str, consumed: float, layer: str
    ) -> None:
        """エネルギー消費を記録する。"""
        ...
```

### 9. Energy Manager

```python
# energy/manager.py
from dataclasses import dataclass
import json

@dataclass
class EnergyBudget:
    """エネルギー予算。JSON シリアライズ/デシリアライズ可能。"""
    total: float
    consumed: float
    remaining: float
    breakdown: dict  # {"brain": float, "body": float, "nervous": float}
    warning_threshold_percent: float

    def to_json(self) -> str:
        ...

    @classmethod
    def from_json(cls, json_str: str) -> "EnergyBudget":
        ...

    def can_afford(self, cost: float) -> bool:
        """指定コストを支払えるか判定する。"""
        return self.remaining >= cost

    def is_low_energy(self) -> bool:
        """エネルギー残量が警告閾値を下回っているか判定する。"""
        return (self.remaining / self.total * 100) < self.warning_threshold_percent

class EnergyManager:
    """エネルギー管理。層別コスト追跡と予算管理を行う。"""

    def __init__(self, k8s_client):
        self.k8s_client = k8s_client

    async def get_budget(self, living_service_name: str) -> EnergyBudget:
        ...

    async def consume(
        self, living_service_name: str, amount: float, layer: str
    ) -> EnergyBudget:
        ...

    async def estimate_request(self, request: dict) -> dict:
        """外部要望のエネルギー見積もりを返す。"""
        ...
```

## データモデル

### CRD スキーマ関係図

```mermaid
erDiagram
    LivingService ||--o{ EvolutionProposal : "generates"
    LivingService ||--|| EvolutionHistory : "has"
    EvolutionProposal }o--|| EvolutionHistory : "recorded in"

    LivingService {
        string name PK
        string purpose
        string purposeModel
        object brainConfig
        object bodyState
        object nervousConfig
        object immunePolicy
        object energy
        object killSwitch
        string phase
    }

    EvolutionProposal {
        string name PK
        string livingServiceRef FK
        int evolutionLevel
        string changeType
        string description
        object rationale
        float estimatedEnergyCost
        list changes
        string phase
        object immuneDecision
    }

    EvolutionHistory {
        string name PK
        string livingServiceRef FK
        list entries
    }
```

### コアデータ構造

```python
# models.py
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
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

@dataclass
class EnergyBreakdown:
    brain: float = 0.0
    body: float = 0.0
    nervous: float = 0.0

    def total_consumed(self) -> float:
        return self.brain + self.body + self.nervous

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

@dataclass
class PolicyViolation:
    policy_name: str
    proposal_detail: str
    reason: str

@dataclass
class PolicyDecision:
    allowed: bool
    evolution_level_override: int | None
    checked_policies: list[dict]
    violations: list[PolicyViolation]
```

### OPA Rego ポリシー例

```rego
# policies/evolution.rego
package lsaas.evolution

import rego.v1

default allow := false

# Level 1: 自動許可
allow if {
    input.evolution_level == 1
    input.change_type in level1_changes
    within_cost_envelope
}

# Level 2: 承認待ち
needs_approval if {
    input.evolution_level == 2
    input.change_type in level2_changes
}

# Level 3: 自動拒否
deny if {
    input.evolution_level == 3
}

deny if {
    input.change_type in level3_changes
}

# コスト上限チェック
within_cost_envelope if {
    input.estimated_energy_cost + input.current_consumed <= input.total_budget
}

deny if {
    not within_cost_envelope
}

# 変更種別の分類
level1_changes := {"scaleChange", "cacheAdjustment", "retryOptimization", "concurrencyAdjustment"}
level2_changes := {"dependencyUpdate", "schemaChange", "minorArchChange"}
level3_changes := {"iamExpansion", "dataEgress", "costSpikeChange", "securityBoundaryChange"}

# 進化レベルの再分類（Brain の自己申告チェック）
reclassified_level := 3 if {
    input.change_type in level3_changes
    input.evolution_level < 3
}

reclassified_level := 2 if {
    input.change_type in level2_changes
    input.evolution_level < 2
}

# 違反詳細
violations[msg] if {
    not within_cost_envelope
    msg := sprintf("コスト上限超過: 提案コスト %.2f + 消費済み %.2f > 予算 %.2f", [
        input.estimated_energy_cost, input.current_consumed, input.total_budget
    ])
}

violations[msg] if {
    input.change_type in level3_changes
    msg := sprintf("Level 3 変更種別 '%s' は自動禁止", [input.change_type])
}
```

## 正当性プロパティ（Correctness Properties）

*プロパティとは、システムの全ての有効な実行において成立すべき特性や振る舞いのことである。人間が読める仕様と機械的に検証可能な正当性保証の橋渡しとなる形式的な記述である。*

### Property 1: CRD バリデーション

*For any* Living_Service リソース、必須フィールド（名前、目的定義、進化レベル制約、コスト上限）が全て存在する場合はバリデーションが成功し、いずれかが欠けている場合はバリデーションが失敗する。また、phase フィールドは常に Healthy / Evolving / Degraded / Stopped のいずれかである。

**Validates: Requirements 1.2, 1.5**

### Property 2: Brain 出力の構造的完全性

*For any* Brain の分析結果、生成された Evolution Proposal は有効な進化レベル（1, 2, 3）を持ち、かつ構造化された根拠（使用メトリクス、推論過程）を含む。

**Validates: Requirements 2.3, 2.4**

### Property 3: 異常メトリクスからの提案生成

*For any* メトリクスセットにおいて、いずれかのメトリクスが定義された閾値を超過している場合、Brain は少なくとも1つの Evolution Proposal を生成する。全メトリクスが閾値内の場合、Brain は no-op（変更なし）を返す。

**Validates: Requirements 2.1**

### Property 4: 構造変更の記録完全性

*For any* 適用された構造変更、Evolution_History のエントリは変更前後のスナップショットと、メタデータ（変更理由、トリガーメトリクス、タイムスタンプ）を含む。

**Validates: Requirements 3.2, 3.3**

### Property 5: データシリアライズのラウンドトリップ

*For any* 有効な StructuralState オブジェクト、EnergyBudget オブジェクト、または EvolutionHistory エントリ、JSON にシリアライズしてからデシリアライズした結果は元のオブジェクトと等価である。

**Validates: Requirements 3.6, 7.4, 8.7**

### Property 6: 閾値超過アラート

*For any* メトリクス値と閾値の組み合わせ、メトリクス値が閾値を超過している場合はアラートイベントが生成され、閾値以下の場合はアラートイベントが生成されない。

**Validates: Requirements 4.4**

### Property 7: ポリシー評価と違反詳細

*For any* Evolution Proposal、Immune_System は許可または拒否の判定を返却する。拒否の場合、レスポンスには違反したポリシー名、提案内容、拒否理由を含む構造化された違反詳細が含まれる。

**Validates: Requirements 5.1, 5.4**

### Property 8: 進化レベル制約

*For any* Evolution Proposal、Level 1 の変更種別は自動許可され、Level 3 の変更種別は自動拒否される。また、提案コスト + 消費済みコストが予算を超過する場合は拒否される。

**Validates: Requirements 5.2, 5.3**

### Property 9: 進化レベル再分類

*For any* Evolution Proposal において、Brain が自己申告した進化レベルが Immune_System の変更種別分類より低い場合、Immune_System はより厳しいレベルを適用する。

**Validates: Requirements 5.7**

### Property 10: Rego ポリシーのラウンドトリップ

*For any* 有効な Rego ポリシー、フォーマットしてから再解析した結果は、同一の入力に対して元のポリシーと等価な評価結果を返す。

**Validates: Requirements 5.6**

### Property 11: 制御ループ失敗時のステータス更新

*For any* 制御ループの実行において、いずれかのステップ（観測、判断、制約検証、実行）が失敗した場合、Living_Service のステータスは Degraded に更新される。

**Validates: Requirements 6.3**

### Property 12: 進化履歴の完全性と時系列順序

*For any* Evolution_History、エントリは時系列順に並び、各エントリは一意の ID、タイムスタンプ、変更種別、変更内容、トリガー情報を含む。

**Validates: Requirements 7.1, 7.2**

### Property 13: 進化履歴のポイントインタイム取得

*For any* Evolution_History と任意の時点、その時点以前の最新スナップショットを取得でき、取得した状態はその時点での実際の構造状態と一致する。

**Validates: Requirements 7.3**

### Property 14: エネルギー層別追跡の整合性

*For any* エネルギー消費イベント、消費後の EnergyBudget の remaining は consumed を total から引いた値と等しく、breakdown の各層の合計は consumed と等しい。

**Validates: Requirements 8.2**

### Property 15: エネルギー認識型 Brain 実行

*For any* 外部要望または Brain の分析要求、Brain はエネルギー見積もりを行い、残りエネルギーで実行不可能な場合はエネルギー追加の提案（必要量、理由、期待効果）を生成する。

**Validates: Requirements 8.3, 8.4, 8.5**

### Property 16: 低エネルギー時の活動制限

*For any* Living_Service において、エネルギー残量が警告閾値を下回っている場合、Level 1 以上の進化提案は実行されず、監視と自己修復のみが許可される。

**Validates: Requirements 8.6**

### Property 17: Reconcile による制御ループ実行

*For any* Reconcile イベント、Meta_Controller は制御ループを1サイクル実行し、各ステップの実行結果を Kubernetes Event として記録する。

**Validates: Requirements 6.2, 6.4**

## エラーハンドリング

### エラー分類と対応

| エラー種別 | 発生箇所 | 対応 |
|---|---|---|
| LLM API 接続失敗 | Brain | no-op を返却、Nervous_System にエラー報告 |
| K8s API 操作失敗 | Body | ロールバック実行、Nervous_System にエラー報告 |
| Prometheus 接続失敗 | Nervous System | コンポーネントを Degraded マーク、Meta_Controller に通知 |
| OPA 接続失敗 | Immune System | 提案を保留（安全側に倒す）、エラー報告 |
| ポリシー違反 | Immune System | 構造化された違反詳細を返却、Evolution_History に記録 |
| エネルギー枯渇 | Energy Manager | 活動を最小限に制限、人間に通知 |
| Kill Switch 発動 | Meta Controller | 全進化プロセス中断、安全停止 |

### エラー伝播フロー

```mermaid
graph LR
    ERR[エラー発生] --> NS[Nervous System に報告]
    NS --> MC[Meta Controller に通知]
    MC --> STATUS[ステータス更新<br/>→ Degraded]
    MC --> EVENT[K8s Event 記録]
    MC --> HISTORY[Evolution History 記録]
```

### フォールバック戦略

1. **Brain フォールバック**: LLM 不可時は no-op（現状維持）。安全側に倒す。
2. **Body フォールバック**: 変更失敗時はロールバック。変更前スナップショットから復元。
3. **Immune System フォールバック**: OPA 不可時は全提案を保留。許可しない。
4. **エネルギー枯渇時**: 監視と自己修復のみ許可。進化活動を停止。

## テスト戦略

### テストフレームワーク

- **ユニットテスト**: pytest
- **プロパティベーステスト**: Hypothesis（Python）
- **統合テスト**: pytest + kind（Kubernetes in Docker）

### プロパティベーステスト設定

- 各プロパティテストは最低 100 イテレーション実行
- 各テストにはデザインドキュメントのプロパティ番号をタグ付け
- タグフォーマット: **Feature: lsaas, Property {number}: {property_text}**
- 各正当性プロパティは1つのプロパティベーステストで実装

### テスト対象の優先度

| 優先度 | テスト対象 | テスト種別 |
|---|---|---|
| 高 | データモデルのシリアライズ（Property 5） | プロパティテスト |
| 高 | Immune System ポリシー評価（Property 7, 8, 9） | プロパティテスト |
| 高 | エネルギー管理（Property 14, 15, 16） | プロパティテスト |
| 高 | CRD バリデーション（Property 1） | プロパティテスト |
| 中 | 閾値アラート（Property 6） | プロパティテスト |
| 中 | 進化履歴（Property 12, 13） | プロパティテスト |
| 中 | 制御ループ（Property 11, 17） | ユニットテスト + プロパティテスト |
| 低 | Brain 出力（Property 2, 3） | ユニットテスト（LLM モック使用） |

### ユニットテストの役割

- 具体的なエッジケース（空入力、境界値、エラー条件）
- LLM フォールバック動作の検証
- Kill Switch 発動シナリオ
- K8s API 操作失敗時のロールバック検証
- コンポーネント間の統合ポイント

### ディレクトリ構成

```
lsaas/
├── src/
│   ├── models.py              # コアデータモデル
│   ├── brain/
│   │   ├── __init__.py
│   │   └── service.py         # Brain Service
│   ├── body/
│   │   ├── __init__.py
│   │   └── manager.py         # Body Manager
│   ├── nervous/
│   │   ├── __init__.py
│   │   └── collector.py       # Nervous System
│   ├── immune/
│   │   ├── __init__.py
│   │   └── engine.py          # Immune System
│   ├── energy/
│   │   ├── __init__.py
│   │   └── manager.py         # Energy Manager
│   └── controller/
│       ├── __init__.py
│       └── operator.py        # Meta Controller (kopf)
├── policies/
│   └── evolution.rego         # OPA Rego ポリシー
├── manifests/
│   ├── crds/
│   │   ├── livingservice.yaml
│   │   ├── evolutionproposal.yaml
│   │   └── evolutionhistory.yaml
│   └── deployment/
│       ├── operator.yaml
│       └── opa.yaml
├── tests/
│   ├── test_models.py
│   ├── test_brain.py
│   ├── test_body.py
│   ├── test_nervous.py
│   ├── test_immune.py
│   ├── test_energy.py
│   ├── test_controller.py
│   └── integration/
│       └── test_control_loop.py
├── pyproject.toml
└── README.md
```
