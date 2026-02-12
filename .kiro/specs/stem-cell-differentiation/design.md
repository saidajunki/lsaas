# 設計書: 幹細胞分化（Stem Cell Differentiation）

## 概要

本設計は、LSaaS の「幹細胞モデル」を実装する。Living_Service が最小限の状態（目的 + エネルギー予算）から、遺伝子（Genetic_Blueprint）に基づく共通基本構造を構築し、Brain（LLM）による目的特化の差別化を経て、実際の kind クラスタ上で動作するサービスへと分化するプロセスを実現する。

既存のフェーズ1（インメモリ PoC）のコンポーネント（Brain、Body、Nervous、Immune、Energy、Meta Controller）を拡張し、以下を追加する：

1. **遺伝子設計図（Genetic Blueprint）**: 全サービス共通の K8s リソーステンプレート
2. **ライフサイクルフェーズ管理**: Stem → Embryo → Infant → Adult の状態遷移
3. **分化エンジン**: Brain による目的分析 + Body による K8s リソース作成
4. **kind クラスタ統合**: 実際の K8s 環境でのリソース管理

> 既存設計については #[[file:.kiro/specs/lsaas/design.md]] を参照。
> 理念については #[[file:docs/philosophy.md]] を参照。

### 技術スタック

| 要素 | 技術 | 備考 |
|---|---|---|
| Operator | kopf | 既存と同一 |
| K8s クライアント | kubernetes Python client | kind クラスタとの通信 |
| LLM | OpenAI API / ローカルフォールバック | 既存 Brain を拡張 |
| ポリシー | OPA + Rego | 分化ポリシーを追加 |
| 監視 | Prometheus | kind クラスタ内にデプロイ |
| サンプルアプリ | FastAPI | 分化デモ用 |
| クラスタ | kind | macOS 対応 |
| コンテナビルド | Docker | kind へのイメージロード |

## アーキテクチャ

### 分化プロセス全体フロー

```mermaid
stateDiagram-v2
    [*] --> Stem: LivingService 作成<br/>(purpose + energy)

    Stem --> Stem: Brain が目的分析<br/>Differentiation_Plan 生成
    Stem --> Embryo: Plan 承認済み<br/>+ Immune 検証通過

    Embryo --> Embryo: Body が K8s リソース作成<br/>(遺伝子 + 差別化要素マージ)
    Embryo --> Infant: 全リソース Running<br/>+ ヘルスチェック通過

    Infant --> Infant: 制御ループ実行<br/>(短間隔: 30秒)
    Infant --> Adult: 直近 N 回安定<br/>+ メトリクス正常

    Adult --> Adult: 制御ループ実行<br/>(通常間隔: 60秒)

    Embryo --> Stem: リソース作成失敗<br/>(ロールバック)
    Infant --> Embryo: 重大障害検出
```

### 遺伝子 + 分化の二層構造

```mermaid
graph TB
    subgraph "遺伝子層（Genetic Blueprint）"
        G1[Deployment テンプレート<br/>リソース制限・セキュリティ]
        G2[Service 定義<br/>ClusterIP]
        G3[監視設定<br/>Prometheus annotations]
        G4[ヘルスチェック<br/>liveness/readiness probe]
        G5[ログ収集設定<br/>stdout/stderr]
        G6[セキュリティコンテキスト<br/>non-root, read-only FS]
    end

    subgraph "分化層（Differentiation Plan）"
        D1[コンテナイメージ<br/>アプリ固有]
        D2[環境変数<br/>ビジネス設定]
        D3[エンドポイント設計<br/>パス・メソッド]
        D4[リソース調整<br/>CPU/メモリ上書き]
        D5[ConfigMap<br/>アプリ設定]
    end

    subgraph "マージ結果（K8s リソース）"
        R1[Deployment]
        R2[Service]
        R3[ConfigMap]
    end

    G1 --> R1
    G2 --> R2
    G3 --> R1
    G4 --> R1
    G5 --> R1
    G6 --> R1
    D1 --> R1
    D2 --> R1
    D3 --> R2
    D4 --> R1
    D5 --> R3
```

### kind クラスタ構成

```mermaid
graph TB
    subgraph "kind Cluster"
        subgraph "lsaas-system namespace"
            OP[Meta Controller<br/>kopf operator]
            OPA[OPA Server]
            PROM[Prometheus]
        end

        subgraph "default namespace（分化先）"
            DEP[Living Service<br/>Deployment]
            SVC[Living Service<br/>Service]
            CM[Living Service<br/>ConfigMap]
        end

        subgraph "Custom Resources"
            LS[LivingService CRD]
            EP[EvolutionProposal CRD]
            EH[EvolutionHistory CRD]
        end
    end

    subgraph "ホストマシン"
        CLI[セットアップスクリプト]
        DOCKER[Docker]
        LLM[LLM API]
    end

    CLI -->|kind create| DOCKER
    OP -->|K8s API| DEP
    OP -->|K8s API| SVC
    OP -->|ポリシー評価| OPA
    OP -->|メトリクス収集| PROM
    OP -->|LLM 呼び出し| LLM
    PROM -->|scrape| DEP
```

## コンポーネントとインターフェース

### 1. Genetic Blueprint（遺伝子設計図）

```python
# src/differentiation/genetic_blueprint.py
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional
import json
import copy

@dataclass
class ResourceLimits:
    cpu_request: str = "100m"
    cpu_limit: str = "500m"
    memory_request: str = "128Mi"
    memory_limit: str = "512Mi"

@dataclass
class ProbeConfig:
    path: str = "/health"
    port: int = 8080
    initial_delay_seconds: int = 10
    period_seconds: int = 15

@dataclass
class SecurityContext:
    run_as_non_root: bool = True
    read_only_root_filesystem: bool = True
    allow_privilege_escalation: bool = False

@dataclass
class MonitoringConfig:
    prometheus_scrape: bool = True
    prometheus_port: int = 8080
    prometheus_path: str = "/metrics"

@dataclass
class GeneticBlueprint:
    """全サービス共通の基本構造テンプレート（遺伝子）。"""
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
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "GeneticBlueprint":
        data = json.loads(json_str)
        data["resource_limits"] = ResourceLimits(**data.get("resource_limits", {}))
        data["liveness_probe"] = ProbeConfig(**data.get("liveness_probe", {}))
        data["readiness_probe"] = ProbeConfig(**data.get("readiness_probe", {}))
        data["security_context"] = SecurityContext(**data.get("security_context", {}))
        data["monitoring"] = MonitoringConfig(**data.get("monitoring", {}))
        return cls(**data)

    def render_deployment(self, name: str, namespace: str,
                          differentiation: "DifferentiationPlan") -> dict:
        """遺伝子 + 分化要素をマージして Deployment マニフェストを生成する。"""
        ...

    def render_service(self, name: str, namespace: str,
                       differentiation: "DifferentiationPlan") -> dict:
        """遺伝子 + 分化要素をマージして Service マニフェストを生成する。"""
        ...

    def render_configmap(self, name: str, namespace: str,
                         differentiation: "DifferentiationPlan") -> Optional[dict]:
        """必要に応じて ConfigMap マニフェストを生成する。"""
        ...
```

### 2. Differentiation Plan（分化計画）

```python
# src/differentiation/plan.py
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional
import json

@dataclass
class DifferentiationPlan:
    """Brain が生成する分化計画。遺伝子の上に差別化要素を定義する。"""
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
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "DifferentiationPlan":
        data = json.loads(json_str)
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DifferentiationPlan":
        return cls(**data)
```

### 3. Lifecycle Manager（ライフサイクル管理）

```python
# src/differentiation/lifecycle.py
from enum import Enum
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

class LifecyclePhase(Enum):
    STEM = "Stem"
    EMBRYO = "Embryo"
    INFANT = "Infant"
    ADULT = "Adult"

# 有効な遷移の定義
VALID_TRANSITIONS = {
    LifecyclePhase.STEM: [LifecyclePhase.EMBRYO],
    LifecyclePhase.EMBRYO: [LifecyclePhase.INFANT, LifecyclePhase.STEM],
    LifecyclePhase.INFANT: [LifecyclePhase.ADULT, LifecyclePhase.EMBRYO],
    LifecyclePhase.ADULT: [],
}

@dataclass
class TransitionResult:
    success: bool
    from_phase: str
    to_phase: str
    reason: str
    unmet_conditions: List[str] = field(default_factory=list)

class LifecycleManager:
    """ライフサイクルフェーズの遷移を管理する。"""

    def __init__(self):
        self._phases: Dict[str, LifecyclePhase] = {}
        self._stable_count: Dict[str, int] = {}

    def get_phase(self, service_name: str) -> LifecyclePhase:
        return self._phases.get(service_name, LifecyclePhase.STEM)

    def can_transition(self, service_name: str,
                       target: LifecyclePhase,
                       context: Dict[str, Any]) -> TransitionResult:
        """遷移条件を検証し、結果を返す。"""
        ...

    def transition(self, service_name: str,
                   target: LifecyclePhase,
                   context: Dict[str, Any]) -> TransitionResult:
        """フェーズ遷移を実行する。条件を満たさない場合は拒否する。"""
        ...

    def record_stable_cycle(self, service_name: str) -> None:
        """安定した制御ループサイクルを記録する。"""
        ...

    def reset_stable_count(self, service_name: str) -> None:
        """安定カウントをリセットする（Degraded 発生時）。"""
        ...
```

### 4. Differentiation Engine（分化エンジン）

```python
# src/differentiation/engine.py
from typing import Any, Dict, List, Optional

class DifferentiationEngine:
    """分化プロセスを統合的に管理するエンジン。"""

    def __init__(self, brain, body, immune, energy,
                 genetic_blueprint: "GeneticBlueprint",
                 lifecycle: "LifecycleManager"):
        self.brain = brain
        self.body = body
        self.immune = immune
        self.energy = energy
        self.blueprint = genetic_blueprint
        self.lifecycle = lifecycle

    async def differentiate(self, living_service: dict) -> dict:
        """分化プロセスを実行する。
        1. 目的分析 → Differentiation_Plan 生成
        2. Immune System による検証
        3. 遺伝子 + 分化要素のマージ
        4. K8s リソース作成
        5. ヘルスチェック
        6. ライフサイクル遷移
        """
        ...

    async def _analyze_purpose(self, purpose: str,
                                energy_remaining: float) -> "DifferentiationPlan":
        """Brain に目的分析を依頼し、分化計画を取得する。"""
        ...

    async def _verify_plan(self, plan: "DifferentiationPlan",
                           energy_budget: dict) -> "PolicyDecision":
        """Immune System で分化計画を検証する。"""
        ...

    async def _build_infrastructure(self, name: str, namespace: str,
                                     plan: "DifferentiationPlan") -> dict:
        """遺伝子 + 分化要素をマージし、K8s リソースを作成する。"""
        ...

    async def _health_check(self, name: str, namespace: str) -> bool:
        """作成したリソースの健全性を確認する。"""
        ...
```

### 5. Kind Cluster Manager

```python
# src/differentiation/kind_manager.py
import subprocess
from typing import Dict, List, Optional

class KindClusterManager:
    """kind クラスタの作成・管理を行う。"""

    def __init__(self, cluster_name: str = "lsaas"):
        self.cluster_name = cluster_name

    def cluster_exists(self) -> bool:
        """kind クラスタが存在するか確認する。"""
        ...

    def create_cluster(self) -> dict:
        """kind クラスタを作成する。"""
        ...

    def delete_cluster(self) -> dict:
        """kind クラスタを削除する。"""
        ...

    def load_image(self, image_name: str) -> dict:
        """コンテナイメージを kind クラスタにロードする。"""
        ...

    def health_check(self) -> dict:
        """クラスタの健全性を確認する。"""
        ...

    def apply_manifests(self, manifests: List[str]) -> dict:
        """YAML マニフェストをクラスタに適用する。"""
        ...
```

### 6. K8s Resource Builder（リソースビルダー）

```python
# src/differentiation/resource_builder.py
from typing import Any, Dict, List, Optional

class K8sResourceBuilder:
    """遺伝子と分化要素をマージして K8s マニフェストを生成する。"""

    def __init__(self, genetic_blueprint: "GeneticBlueprint"):
        self.blueprint = genetic_blueprint

    def build_deployment(self, name: str, namespace: str,
                         plan: "DifferentiationPlan") -> dict:
        """Deployment マニフェストを生成する。
        遺伝子の共通構造（リソース制限、セキュリティ、プローブ等）に
        分化要素（イメージ、環境変数、リソース上書き）をマージする。
        """
        ...

    def build_service(self, name: str, namespace: str,
                      plan: "DifferentiationPlan") -> dict:
        """Service マニフェストを生成する。"""
        ...

    def build_configmap(self, name: str, namespace: str,
                        plan: "DifferentiationPlan") -> Optional[dict]:
        """ConfigMap マニフェストを生成する（config_data がある場合のみ）。"""
        ...

    def build_all(self, name: str, namespace: str,
                  plan: "DifferentiationPlan") -> List[dict]:
        """全リソースマニフェストを生成する。"""
        ...
```

### 7. Sample App Generator

```python
# src/differentiation/sample_app.py
from typing import Dict, Optional

class SampleAppGenerator:
    """分化デモ用のサンプルアプリケーションを生成する。"""

    def generate_app_code(self, purpose: str,
                          endpoints: list) -> str:
        """FastAPI アプリケーションコードを生成する。"""
        ...

    def generate_dockerfile(self) -> str:
        """Dockerfile を生成する。"""
        ...

    def build_image(self, app_dir: str,
                    image_name: str) -> dict:
        """Docker イメージをビルドする。"""
        ...
```

### 8. 拡張された Brain Service

既存の `BrainService` を拡張し、目的分析と分化計画生成の機能を追加する。

```python
# src/brain/service.py に追加
class BrainService:
    # ... 既存メソッド ...

    async def analyze_purpose(self, purpose: str,
                               energy_remaining: float) -> "DifferentiationPlan":
        """目的を分析し、Differentiation_Plan を生成する。
        LLM を使用して目的を解釈し、必要なインフラ構成を設計する。
        LLM 失敗時は最小構成のフォールバックを返す。
        """
        ...

    def _generate_fallback_plan(self, purpose: str) -> "DifferentiationPlan":
        """LLM 失敗時のフォールバック分化計画を生成する。
        遺伝子の共通構造のみを使用した最小構成。
        """
        ...
```

### 9. 拡張された Body Manager

既存の `BodyManager` を拡張し、実際の K8s リソース作成機能を追加する。

```python
# src/body/manager.py に追加
class BodyManager:
    # ... 既存メソッド ...

    async def create_resources(self, manifests: List[dict],
                                namespace: str) -> dict:
        """K8s リソースを作成する。失敗時はロールバック。"""
        ...

    async def cleanup_resources(self, resources: List[dict],
                                 namespace: str) -> dict:
        """作成済みリソースをクリーンアップする。"""
        ...

    async def check_resource_status(self, name: str,
                                     namespace: str) -> dict:
        """リソースの状態（Running、Pending 等）を確認する。"""
        ...
```

### 10. 拡張された Meta Controller

既存の `MetaController` を拡張し、分化プロセスとライフサイクル管理を統合する。

```python
# src/controller/operator.py に追加
class MetaController:
    # ... 既存メソッド ...

    def __init__(self, ..., differentiation_engine=None, lifecycle=None):
        # ... 既存の初期化 ...
        self.differentiation = differentiation_engine
        self.lifecycle = lifecycle

    async def reconcile(self, living_service: dict) -> dict:
        """拡張された reconcile。
        Lifecycle_Phase に応じて分化プロセスまたは通常制御ループを実行する。
        - Stem: 分化プロセス開始
        - Embryo: リソース作成の監視
        - Infant: 短間隔の制御ループ
        - Adult: 通常間隔の制御ループ
        """
        ...
```

## データモデル

### 新規データモデル

```python
# src/models.py に追加

class LifecyclePhase(Enum):
    STEM = "Stem"
    EMBRYO = "Embryo"
    INFANT = "Infant"
    ADULT = "Adult"

@dataclass
class ResourceLimits:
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
class GeneticBlueprint:
    version: str
    resource_limits: ResourceLimits
    liveness_probe: ProbeConfig
    readiness_probe: ProbeConfig
    security_context: dict
    monitoring: dict
    replicas: int
    service_type: str
    labels: Dict[str, str]

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "GeneticBlueprint":
        data = json.loads(json_str)
        data["resource_limits"] = ResourceLimits(**data["resource_limits"])
        data["liveness_probe"] = ProbeConfig(**data["liveness_probe"])
        data["readiness_probe"] = ProbeConfig(**data["readiness_probe"])
        return cls(**data)

@dataclass
class DifferentiationPlan:
    purpose: str
    container_image: str
    container_port: int
    environment_variables: Dict[str, str]
    endpoints: List[Dict[str, str]]
    resource_overrides: Optional[Dict[str, str]]
    config_data: Dict[str, str]
    estimated_energy_cost: float
    rationale: Dict[str, Any]

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "DifferentiationPlan":
        data = json.loads(json_str)
        return cls(**data)
```

### CRD 拡張

```yaml
# LivingService CRD に追加するフィールド
spec:
  # ... 既存フィールド ...
  lifecycle:
    phase: Stem  # Stem | Embryo | Infant | Adult
    stableCycleThreshold: 5  # Adult 遷移に必要な安定サイクル数
  differentiation:
    geneticBlueprintRef: "default"  # 使用する遺伝子テンプレート名
status:
  # ... 既存フィールド ...
  lifecycle:
    currentPhase: Stem
    lastTransitionTime: "2024-01-15T10:30:00Z"
    differentiationPlanRef: ""
    createdResources: []
    stableCycleCount: 0
```

### データフロー図

```mermaid
sequenceDiagram
    participant User as ユーザー
    participant MC as Meta Controller
    participant LC as Lifecycle Manager
    participant BR as Brain
    participant IS as Immune System
    participant RB as Resource Builder
    participant BD as Body
    participant NS as Nervous System

    User->>MC: LivingService 作成<br/>(purpose + energy)
    MC->>LC: フェーズ設定: Stem

    Note over MC: === Stem フェーズ ===
    MC->>BR: 目的分析依頼
    BR-->>MC: Differentiation_Plan
    MC->>IS: 分化計画検証
    IS-->>MC: 承認
    MC->>LC: 遷移: Stem → Embryo

    Note over MC: === Embryo フェーズ ===
    MC->>RB: 遺伝子 + 分化要素マージ
    RB-->>MC: K8s マニフェスト群
    MC->>BD: リソース作成
    BD-->>MC: 作成完了
    MC->>BD: ヘルスチェック
    BD-->>MC: 全リソース Running
    MC->>LC: 遷移: Embryo → Infant

    Note over MC: === Infant フェーズ ===
    loop 制御ループ（30秒間隔）
        MC->>NS: メトリクス収集
        NS-->>MC: メトリクスデータ
        MC->>BR: 分析
        BR-->>MC: 提案 or no-op
        MC->>LC: 安定サイクル記録
    end
    MC->>LC: 遷移: Infant → Adult

    Note over MC: === Adult フェーズ ===
    loop 制御ループ（60秒間隔）
        MC->>NS: メトリクス収集
        MC->>BR: 分析
    end
```


## 正当性プロパティ（Correctness Properties）

*プロパティとは、システムの全ての有効な実行において成立すべき特性や振る舞いのことである。人間が読める仕様と機械的に検証可能な正当性保証の橋渡しとなる形式的な記述である。*

### Property 1: データモデルのラウンドトリップ

*For any* 有効な GeneticBlueprint オブジェクトまたは DifferentiationPlan オブジェクト、JSON にシリアライズしてからデシリアライズした結果は元のオブジェクトと等価である。

**Validates: Requirements 1.5, 1.6, 3.7, 3.8**

### Property 2: ライフサイクルフェーズの有効性

*For any* Living_Service、Lifecycle_Phase は常に Stem / Embryo / Infant / Adult のいずれかであり、新規作成時は必ず Stem に設定される。

**Validates: Requirements 2.1, 2.2**

### Property 3: ライフサイクル遷移ガード

*For any* ライフサイクル遷移の試行において：
- Stem → Embryo: Differentiation_Plan が存在し Immune_System の承認がある場合のみ成功する
- Embryo → Infant: 基本インフラ（Deployment、Service）が Running 状態の場合のみ成功する
- Infant → Adult: メトリクス収集が正常で直近の制御ループが安定している場合のみ成功する
- 条件を満たさない遷移は拒否され、不足条件の詳細が返却される

**Validates: Requirements 2.3, 2.4, 2.5, 2.7**

### Property 4: ライフサイクル遷移の履歴記録

*For any* 成功したライフサイクル遷移、Evolution_History にエントリが追加され、遷移前後のフェーズとタイムスタンプが記録される。

**Validates: Requirements 2.6**

### Property 5: Brain が生成する分化計画の構造的完全性

*For any* 目的文字列に対して Brain が生成する DifferentiationPlan は、コンテナイメージ、エンドポイント設計、エネルギー見積もり（非負値）、および根拠（非空）を含む。

**Validates: Requirements 3.1, 3.2, 3.4, 3.5**

### Property 6: 遺伝子と分化要素のマージ保全性

*For any* GeneticBlueprint と DifferentiationPlan のマージ結果において、遺伝子の共通構造要素（リソース制限、セキュリティコンテキスト、プローブ設定、監視設定）が全て保持され、分化要素（コンテナイメージ、環境変数）が追加されている。

**Validates: Requirements 3.3**

### Property 7: Immune System の分化ポリシー評価

*For any* DifferentiationPlan において、Immune_System はリソース制限の妥当性、namespace の制約、コンテナイメージの許可リスト、ポート範囲の制約、および Cost_Envelope を検証し、いずれかに違反する場合は拒否する。

**Validates: Requirements 5.1, 5.2, 5.3**

### Property 8: Immune System の違反詳細

*For any* Immune_System が拒否した DifferentiationPlan、レスポンスには違反したポリシー名、計画内容、拒否理由を含む構造化された違反詳細が含まれる。

**Validates: Requirements 5.4**

### Property 9: リソース作成失敗時のロールバック

*For any* K8s リソース作成において一部が失敗した場合、作成済みリソースがクリーンアップされ、エラーの詳細が報告される。

**Validates: Requirements 4.2, 4.5**

### Property 10: 安定サイクルによる Adult 遷移

*For any* Infant フェーズの Living_Service において、直近 N 回の制御ループサイクルで Degraded 状態が発生しなかった場合、Lifecycle_Phase が Adult に遷移する。Degraded が発生した場合は安定カウントがリセットされる。

**Validates: Requirements 7.3**

### Property 11: ライフサイクルに応じた制御ループ間隔

*For any* Living_Service において、Infant フェーズでは制御ループ間隔が 30 秒、Adult フェーズでは 60 秒に設定される。

**Validates: Requirements 7.4**

### Property 12: サンプルアプリの必須エンドポイント

*For any* 生成されたサンプルアプリケーションコード、ヘルスチェックエンドポイント（/health）のルート定義が含まれる。

**Validates: Requirements 8.2**

### Property 13: 分化プロセスのイベント記録

*For any* 分化プロセスの実行において、各ステップ（目的分析、設計生成、ポリシー検証、リソース作成、ヘルスチェック）の進行状況がイベントとして記録される。失敗時は失敗の詳細と推奨対処方法が含まれる。

**Validates: Requirements 9.1, 9.4**

### Property 14: 分化完了サマリー

*For any* 完了した分化プロセス、Living_Service のステータスに所要時間、作成リソース数、消費エネルギーを含むサマリーが記録される。

**Validates: Requirements 9.2**

## エラーハンドリング

### エラー分類と対応

| エラー種別 | 発生箇所 | 対応 |
|---|---|---|
| LLM API 接続失敗 | Brain（目的分析） | 遺伝子のみの最小構成フォールバックを使用 |
| K8s リソース作成失敗 | Body（分化実行） | 作成済みリソースをクリーンアップ、Lifecycle_Phase を Stem に戻す |
| Immune System 拒否 | Immune（計画検証） | 違反詳細をイベント記録、分化プロセスを中断 |
| kind クラスタ不在 | Kind Manager | エラーメッセージとセットアップ手順を提示 |
| Pod 起動失敗 | Body（ヘルスチェック） | Embryo フェーズに留まり、リトライまたはロールバック |
| エネルギー不足 | Energy Manager | 分化プロセスを中断、エネルギー追加提案を生成 |
| Docker ビルド失敗 | Sample App Generator | エラー詳細を記録、分化プロセスを中断 |

### エラー伝播フロー

```mermaid
graph LR
    ERR[分化エラー発生] --> EVENT[K8s Event 記録<br/>詳細 + 推奨対処]
    ERR --> CLEANUP[リソースクリーンアップ]
    ERR --> PHASE[フェーズロールバック<br/>→ 前フェーズ]
    ERR --> NS[Nervous System 報告]
    ERR --> HISTORY[Evolution History 記録]
```

### フォールバック戦略

1. **Brain フォールバック**: LLM 不可時は遺伝子の共通構造のみを使用した最小構成テンプレートを返す
2. **Body フォールバック**: リソース作成失敗時は作成済みリソースを全てクリーンアップし、Stem フェーズに戻す
3. **Immune System フォールバック**: OPA 不可時は全計画を保留（安全側に倒す）
4. **kind クラスタ不在**: 分化プロセスを開始せず、セットアップ手順を提示

## テスト戦略

### テストフレームワーク

- **ユニットテスト**: pytest
- **プロパティベーステスト**: Hypothesis（Python）
- **統合テスト**: pytest + kind（実際の K8s クラスタ使用）

### プロパティベーステスト設定

- 各プロパティテストは最低 100 イテレーション実行
- 各テストにはデザインドキュメントのプロパティ番号をタグ付け
- タグフォーマット: **Feature: stem-cell-differentiation, Property {number}: {property_text}**
- 各正当性プロパティは1つのプロパティベーステストで実装

### テスト対象の優先度

| 優先度 | テスト対象 | テスト種別 |
|---|---|---|
| 高 | データモデルのラウンドトリップ（Property 1） | プロパティテスト |
| 高 | ライフサイクル遷移ガード（Property 3） | プロパティテスト |
| 高 | 遺伝子 + 分化マージ保全性（Property 6） | プロパティテスト |
| 高 | Immune System 分化ポリシー（Property 7, 8） | プロパティテスト |
| 中 | Brain 分化計画の完全性（Property 5） | プロパティテスト（LLM モック） |
| 中 | リソース作成ロールバック（Property 9） | プロパティテスト |
| 中 | 安定サイクル → Adult 遷移（Property 10） | プロパティテスト |
| 中 | 分化イベント記録（Property 13, 14） | プロパティテスト |
| 低 | ライフサイクルフェーズ有効性（Property 2） | プロパティテスト |
| 低 | 制御ループ間隔（Property 11） | ユニットテスト |
| 低 | サンプルアプリ（Property 12） | ユニットテスト |

### ユニットテストの役割

- LLM フォールバック動作の検証（Brain が LLM 失敗時に最小構成を返すこと）
- kind クラスタ不在時のエラーハンドリング
- Docker ビルド失敗時の処理
- 具体的なサンプルアプリ生成の検証
- CRD スキーマの拡張フィールド検証

### ディレクトリ構成（追加分）

```
lsaas/
├── src/
│   ├── differentiation/          # 新規: 分化エンジン
│   │   ├── __init__.py
│   │   ├── genetic_blueprint.py  # 遺伝子設計図
│   │   ├── plan.py               # 分化計画
│   │   ├── lifecycle.py          # ライフサイクル管理
│   │   ├── engine.py             # 分化エンジン
│   │   ├── resource_builder.py   # K8s リソースビルダー
│   │   ├── kind_manager.py       # kind クラスタ管理
│   │   └── sample_app.py         # サンプルアプリ生成
│   ├── brain/
│   │   └── service.py            # 拡張: analyze_purpose() 追加
│   ├── body/
│   │   └── manager.py            # 拡張: create_resources() 追加
│   └── controller/
│       └── operator.py           # 拡張: ライフサイクル統合
├── templates/
│   └── genetic_blueprint.yaml    # デフォルト遺伝子テンプレート
├── scripts/
│   ├── setup_kind.sh             # kind クラスタセットアップ
│   └── teardown_kind.sh          # kind クラスタ削除
├── policies/
│   └── differentiation.rego      # 分化ポリシー（OPA）
├── tests/
│   ├── test_genetic_blueprint.py
│   ├── test_differentiation_plan.py
│   ├── test_lifecycle.py
│   ├── test_differentiation_engine.py
│   ├── test_resource_builder.py
│   └── test_sample_app.py
```
