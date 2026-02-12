# 実装計画: LSaaS（Living System as a Service）

## 概要

Kubernetes 上で Living Service の制御ループ（観測→判断→制約検証→実行）を実現する PoC を、Python（kopf operator）で実装する。フェーズ1（要件 1〜8）を対象とする。

## タスク

- [x] 1. プロジェクト基盤とコアデータモデルの構築
  - [x] 1.1 プロジェクト構造とパッケージ設定を作成する
    - `pyproject.toml`（pytest, hypothesis, kopf, kubernetes, opentelemetry, httpx 等の依存定義）
    - `src/` 以下のディレクトリ構造（brain/, body/, nervous/, immune/, energy/, controller/）と `__init__.py`
    - `tests/` ディレクトリ構造
    - `policies/` ディレクトリ
    - `manifests/crds/` ディレクトリ
    - _Requirements: 1.1_

  - [x] 1.2 コアデータモデル（models.py）を実装する
    - `ServicePhase`, `EvolutionLevel`, `ChangeType` の Enum 定義
    - `EvolutionEntry`, `EnergyBreakdown`, `EnergyBudget`, `StructuralState`, `PolicyViolation`, `PolicyDecision` の dataclass 定義
    - 各データモデルの `to_json()` / `from_json()` / `to_dict()` / `from_dict()` メソッド
    - _Requirements: 3.5, 3.6, 7.2, 8.7_

  - [x]* 1.3 データモデルのシリアライズ ラウンドトリップ プロパティテストを作成する
    - **Property 5: データシリアライズのラウンドトリップ**
    - Hypothesis で StructuralState, EnergyBudget, EvolutionEntry のカスタムストラテジーを定義
    - 各型について `from_json(obj.to_json()) == obj` を検証
    - **Validates: Requirements 3.6, 7.4, 8.7**

- [x] 2. Immune System（制約エンジン）の実装
  - [x] 2.1 OPA Rego ポリシーファイルを作成する
    - `policies/evolution.rego` に進化レベル制約、コスト上限チェック、変更種別分類、違反詳細を実装
    - _Requirements: 5.1, 5.2, 5.3, 5.5_

  - [x] 2.2 Immune System エンジン（immune/engine.py）を実装する
    - `ImmuneSystem` クラス: OPA REST API クライアント
    - `evaluate_proposal()`: Evolution Proposal を OPA で評価し `PolicyDecision` を返却
    - `classify_evolution_level()`: 変更種別から進化レベルを独立分類
    - 進化レベル再分類ロジック（Brain の自己申告より厳しいレベルを適用）
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.7_

  - [x]* 2.3 Immune System のプロパティテストを作成する
    - **Property 7: ポリシー評価と違反詳細** — *For any* proposal、許可/拒否判定を返却し、拒否時は構造化された違反詳細を含む
    - **Property 8: 進化レベル制約** — *For any* proposal、Level 1 は自動許可、Level 3 は自動拒否、コスト超過は拒否
    - **Property 9: 進化レベル再分類** — *For any* proposal、Brain の自己申告が Immune System の分類より低い場合、より厳しいレベルを適用
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.7**

  - [x]* 2.4 Immune System のユニットテストを作成する
    - OPA 接続失敗時のフォールバック（全提案保留）
    - 具体的なポリシー違反シナリオ
    - _Requirements: 5.4_

- [x] 3. チェックポイント - データモデルと Immune System のテスト確認
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Energy Manager の実装
  - [x] 4.1 Energy Manager（energy/manager.py）を実装する
    - `EnergyManager` クラス: エネルギー予算の CRUD と消費追跡
    - `get_budget()`: Living Service のエネルギー予算を取得
    - `consume()`: エネルギーを消費し層別に記録
    - `estimate_request()`: 外部要望のエネルギー見積もり
    - `can_afford()` / `is_low_energy()` の判定ロジック
    - _Requirements: 8.1, 8.2, 8.3, 8.6_

  - [x]* 4.2 Energy Manager のプロパティテストを作成する
    - **Property 14: エネルギー層別追跡の整合性** — *For any* 消費イベント、remaining == total - consumed、breakdown 合計 == consumed
    - **Property 16: 低エネルギー時の活動制限** — *For any* Living_Service、エネルギー残量が警告閾値以下の場合、is_low_energy() が True を返す
    - **Validates: Requirements 8.2, 8.6**

- [x] 5. Nervous System（観測層）の実装
  - [x] 5.1 Nervous System（nervous/collector.py）を実装する
    - `NervousSystem` クラス: Prometheus クエリクライアント
    - `collect_metrics()`: Prometheus からメトリクスを収集
    - `check_thresholds()`: メトリクスと閾値を比較し `AlertEvent` リストを返却
    - `report_component_status()`: コンポーネント状態の報告
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [x]* 5.2 Nervous System のプロパティテストを作成する
    - **Property 6: 閾値超過アラート** — *For any* メトリクス値と閾値の組み合わせ、超過時はアラート生成、閾値以下はアラートなし
    - **Validates: Requirements 4.4**

- [x] 6. Brain Service（認知・意思決定層）の実装
  - [x] 6.1 Brain Service（brain/service.py）を実装する
    - `BrainService` クラス: LLM クライアント統合
    - `analyze()`: メトリクスと構造記憶を分析し Evolution Proposal を生成（エネルギー残量チェック含む）
    - `estimate_energy()`: 外部要望のエネルギー見積もり
    - `classify_evolution_level()`: 変更種別から進化レベルを分類
    - LLM API 失敗時のフォールバック（no-op 返却）
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 8.3, 8.4, 8.5_

  - [x]* 6.2 Brain Service のプロパティテストを作成する（LLM モック使用）
    - **Property 2: Brain 出力の構造的完全性** — *For any* 分析結果、有効な進化レベルと構造化された根拠を含む
    - **Property 3: 異常メトリクスからの提案生成** — *For any* 閾値超過メトリクス、少なくとも1つの提案を生成
    - **Property 15: エネルギー認識型 Brain 実行** — *For any* 要求、エネルギー不足時はエネルギー追加提案を生成
    - **Validates: Requirements 2.1, 2.3, 2.4, 8.3, 8.4, 8.5**

  - [x]* 6.3 Brain Service のユニットテストを作成する
    - LLM API 接続失敗時の no-op フォールバック
    - エネルギー不足時の実行拒否
    - _Requirements: 2.5, 8.3_

- [x] 7. チェックポイント - 全層の個別テスト確認
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Body Manager（構造記憶層）の実装
  - [x] 8.1 Body Manager（body/manager.py）を実装する
    - `BodyManager` クラス: Kubernetes リソース変更管理
    - `apply_change()`: Evolution Proposal に基づく K8s リソース変更（失敗時ロールバック）
    - `get_structural_memory()`: 構造記憶の取得
    - `snapshot()`: 構造状態スナップショットの取得
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

  - [x]* 8.2 Body Manager のプロパティテストを作成する
    - **Property 4: 構造変更の記録完全性** — *For any* 適用された変更、履歴エントリは前後スナップショットとメタデータを含む
    - **Validates: Requirements 3.2, 3.3**

- [x] 9. Evolution History の実装
  - [x] 9.1 Evolution History 管理機能を実装する
    - `EvolutionHistoryManager` クラス: 履歴の追加、検索、エクスポート/インポート
    - `add_entry()`: エントリ追加（一意 ID、タイムスタンプ自動付与）
    - `get_snapshot_at()`: 特定時点のスナップショット取得
    - `export_json()` / `import_json()`: JSON エクスポート/インポート
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

  - [x]* 9.2 Evolution History のプロパティテストを作成する
    - **Property 12: 進化履歴の完全性と時系列順序** — *For any* 履歴、エントリは時系列順で必須フィールドを含む
    - **Property 13: ポイントインタイム取得** — *For any* 履歴と時点、その時点以前の最新スナップショットを取得可能
    - **Validates: Requirements 7.1, 7.2, 7.3**

- [x] 10. Kubernetes CRD マニフェストの作成
  - [x] 10.1 CRD YAML マニフェストを作成する
    - `manifests/crds/livingservice.yaml`: LivingService CRD（spec/status 含む）
    - `manifests/crds/evolutionproposal.yaml`: EvolutionProposal CRD
    - `manifests/crds/evolutionhistory.yaml`: EvolutionHistory CRD
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 1.7_

  - [x]* 10.2 CRD バリデーションのプロパティテストを作成する
    - **Property 1: CRD バリデーション** — *For any* Living_Service リソース、必須フィールド完備時は成功、欠落時は失敗
    - **Validates: Requirements 1.2, 1.5**

- [x] 11. Meta Controller（統合 Operator）の実装
  - [x] 11.1 Meta Controller（controller/operator.py）を実装する
    - kopf ハンドラ: `@kopf.on.create`, `@kopf.on.update`, `@kopf.on.timer`
    - `reconcile()`: 制御ループ1サイクル（観測→判断→制約検証→実行）
    - `handle_kill_switch()`: Kill Switch 発動処理
    - `update_energy()`: エネルギー消費記録
    - 低エネルギー時の活動制限ロジック
    - 各ステップの K8s Event 記録
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 8.1, 8.6_

  - [x]* 11.2 Meta Controller のプロパティテストを作成する
    - **Property 11: 制御ループ失敗時のステータス更新** — *For any* ステップ失敗、ステータスが Degraded に更新される
    - **Property 17: Reconcile による制御ループ実行** — *For any* Reconcile イベント、1サイクル実行し結果を Event 記録
    - **Validates: Requirements 6.2, 6.3, 6.4**

  - [x]* 11.3 Meta Controller のユニットテストを作成する
    - Kill Switch 発動シナリオ
    - 制御ループの各ステップ失敗パターン
    - _Requirements: 6.3, 6.5_

- [x] 12. デプロイメントマニフェストと統合
  - [x] 12.1 Kubernetes デプロイメントマニフェストを作成する
    - `manifests/deployment/operator.yaml`: Meta Controller Operator のデプロイメント
    - `manifests/deployment/opa.yaml`: OPA サーバーのデプロイメント
    - RBAC 設定（ServiceAccount, ClusterRole, ClusterRoleBinding）
    - _Requirements: 1.1, 5.5, 6.1_

  - [x] 12.2 全コンポーネントを Meta Controller に統合する
    - kopf operator のエントリポイント設定
    - 各層（Brain, Body, Nervous, Immune, Energy）の初期化と依存注入
    - 設定ファイル（環境変数 / ConfigMap）の読み込み
    - _Requirements: 6.1_

- [x] 13. 最終チェックポイント - 全テスト通過確認
  - Ensure all tests pass, ask the user if questions arise.

## 備考

- `*` マーク付きのタスクはオプション（テスト関連）であり、スキップ可能
- 各タスクは特定の要件にトレース可能
- チェックポイントで段階的に品質を確認
- プロパティテストは Hypothesis ライブラリを使用し、最低 100 イテレーション実行
- フェーズ2（要件 9〜14）のタスクは本計画には含まない
