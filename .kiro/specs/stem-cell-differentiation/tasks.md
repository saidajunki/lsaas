# 実装計画: 幹細胞分化（Stem Cell Differentiation）

## 概要

既存の LSaaS フェーズ1（インメモリ PoC）を拡張し、幹細胞分化機能を実装する。遺伝子設計図（Genetic Blueprint）による共通基本構造と、Brain による目的特化の分化計画を組み合わせ、実際の kind クラスタ上で Living Service を自律的に構築するプロセスを実現する。

## タスク

- [x] 1. 分化モジュールの基盤構築とデータモデル
  - [x] 1.1 分化モジュールのディレクトリ構造を作成する
    - `src/differentiation/__init__.py` を作成
    - `templates/` ディレクトリを作成
    - `scripts/` ディレクトリを作成
    - _Requirements: 1.1_

  - [x] 1.2 LifecyclePhase Enum と関連データモデルを `src/models.py` に追加する
    - `LifecyclePhase` Enum（Stem / Embryo / Infant / Adult）
    - `ResourceLimits`, `ProbeConfig` dataclass
    - _Requirements: 2.1_

  - [x] 1.3 GeneticBlueprint データモデルを `src/differentiation/genetic_blueprint.py` に実装する
    - `GeneticBlueprint` dataclass（resource_limits, probes, security_context, monitoring, replicas, service_type, labels）
    - `to_json()` / `from_json()` メソッド
    - デフォルト値による共通基本構造の定義
    - _Requirements: 1.1, 1.5, 1.6_

  - [x] 1.4 DifferentiationPlan データモデルを `src/differentiation/plan.py` に実装する
    - `DifferentiationPlan` dataclass（purpose, container_image, container_port, environment_variables, endpoints, resource_overrides, config_data, estimated_energy_cost, rationale）
    - `to_json()` / `from_json()` / `to_dict()` / `from_dict()` メソッド
    - _Requirements: 3.7, 3.8_

  - [ ]* 1.5 データモデルのラウンドトリップ プロパティテストを作成する
    - **Property 1: データモデルのラウンドトリップ**
    - Hypothesis で GeneticBlueprint, DifferentiationPlan のカスタムストラテジーを定義
    - 各型について `from_json(obj.to_json()) == obj` を検証
    - **Validates: Requirements 1.5, 1.6, 3.7, 3.8**

- [x] 2. ライフサイクル管理の実装
  - [x] 2.1 LifecycleManager を `src/differentiation/lifecycle.py` に実装する
    - `LifecycleManager` クラス: フェーズ管理、遷移条件検証、安定サイクル追跡
    - `get_phase()`: 現在のフェーズ取得
    - `can_transition()`: 遷移条件の検証（Stem→Embryo: Plan存在+承認、Embryo→Infant: インフラRunning、Infant→Adult: 安定サイクル達成）
    - `transition()`: フェーズ遷移の実行（条件不足時は拒否+詳細返却）
    - `record_stable_cycle()` / `reset_stable_count()`: 安定サイクル管理
    - `VALID_TRANSITIONS` 定義
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7_

  - [ ]* 2.2 ライフサイクル遷移のプロパティテストを作成する
    - **Property 2: ライフサイクルフェーズの有効性** — *For any* Living_Service、フェーズは常に有効値で、新規作成時は Stem
    - **Property 3: ライフサイクル遷移ガード** — *For any* 遷移試行、条件を満たす場合のみ成功し、不足時は拒否+詳細返却
    - **Property 4: ライフサイクル遷移の履歴記録** — *For any* 成功した遷移、履歴にエントリが追加される
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7**

- [x] 3. チェックポイント - データモデルとライフサイクルのテスト確認
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. K8s リソースビルダーの実装
  - [x] 4.1 K8sResourceBuilder を `src/differentiation/resource_builder.py` に実装する
    - `K8sResourceBuilder` クラス: 遺伝子 + 分化要素のマージロジック
    - `build_deployment()`: Deployment マニフェスト生成（遺伝子のリソース制限、セキュリティ、プローブ + 分化のイメージ、環境変数、リソース上書き）
    - `build_service()`: Service マニフェスト生成（遺伝子の ClusterIP + 分化のポート設定）
    - `build_configmap()`: ConfigMap マニフェスト生成（config_data がある場合のみ）
    - `build_all()`: 全リソースマニフェスト一括生成
    - _Requirements: 3.3, 4.1_

  - [ ]* 4.2 リソースビルダーのプロパティテストを作成する
    - **Property 6: 遺伝子と分化要素のマージ保全性** — *For any* GeneticBlueprint と DifferentiationPlan、マージ結果は遺伝子の共通構造を全て保持し、分化要素が追加されている
    - **Validates: Requirements 3.3**

- [x] 5. Immune System の分化ポリシー拡張
  - [x] 5.1 分化ポリシー Rego ファイルを `policies/differentiation.rego` に作成する
    - リソース制限の妥当性チェック（CPU/メモリの上限・下限）
    - namespace の制約チェック
    - コンテナイメージの許可リストチェック
    - ポート範囲の制約チェック
    - Cost_Envelope チェック
    - _Requirements: 5.1, 5.2, 5.3_

  - [x] 5.2 ImmuneSystem に分化計画評価メソッドを追加する
    - `evaluate_differentiation_plan()`: DifferentiationPlan を分化ポリシーで評価
    - 違反時の構造化レスポンス（ポリシー名、計画内容、拒否理由）
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [ ]* 5.3 Immune System 分化ポリシーのプロパティテストを作成する
    - **Property 7: Immune System の分化ポリシー評価** — *For any* DifferentiationPlan、ポリシー違反がある場合は拒否される
    - **Property 8: Immune System の違反詳細** — *For any* 拒否された計画、構造化された違反詳細が含まれる
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4**

- [x] 6. Brain Service の目的分析拡張
  - [x] 6.1 BrainService に目的分析メソッドを追加する
    - `analyze_purpose()`: 目的文字列を分析し DifferentiationPlan を生成（LLM 使用）
    - `_analyze_purpose_locally()`: ローカルフォールバック（ルールベース）
    - `_generate_fallback_plan()`: LLM 失敗時の最小構成フォールバック（遺伝子のみ）
    - 生成される計画にエネルギー見積もりと根拠を含める
    - _Requirements: 3.1, 3.2, 3.4, 3.5, 3.6_

  - [ ]* 6.2 Brain 分化計画生成のプロパティテストを作成する（LLM モック使用）
    - **Property 5: Brain が生成する分化計画の構造的完全性** — *For any* 目的文字列、生成される計画はコンテナイメージ、エネルギー見積もり（非負）、根拠（非空）を含む
    - **Validates: Requirements 3.1, 3.2, 3.4, 3.5**

- [x] 7. チェックポイント - リソースビルダー、Immune、Brain のテスト確認
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Body Manager の K8s リソース作成拡張
  - [x] 8.1 BodyManager に K8s リソース作成メソッドを追加する
    - `create_resources()`: マニフェストリストから K8s リソースを作成（kubernetes Python クライアント使用）
    - `cleanup_resources()`: 作成済みリソースのクリーンアップ（ロールバック用）
    - `check_resource_status()`: リソース状態確認（Pod Running、Service エンドポイント）
    - 失敗時のロールバックロジック（作成済みリソースを逆順で削除）
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6_

  - [ ]* 8.2 リソース作成ロールバックのプロパティテストを作成する
    - **Property 9: リソース作成失敗時のロールバック** — *For any* リソース作成で一部が失敗した場合、作成済みリソースがクリーンアップされる
    - **Validates: Requirements 4.2, 4.5**

- [x] 9. 分化エンジンの実装
  - [x] 9.1 DifferentiationEngine を `src/differentiation/engine.py` に実装する
    - `differentiate()`: 分化プロセスの統合実行（目的分析→検証→マージ→リソース作成→ヘルスチェック→遷移）
    - `_analyze_purpose()`: Brain への目的分析依頼
    - `_verify_plan()`: Immune System での計画検証
    - `_build_infrastructure()`: 遺伝子+分化要素マージ → K8s リソース作成
    - `_health_check()`: 作成リソースの健全性確認
    - 各ステップの K8s Event 記録
    - エラー時のロールバックとフェーズ戻し
    - _Requirements: 3.1, 4.1, 5.1, 9.1, 9.4_

  - [ ]* 9.2 分化プロセスのイベント記録プロパティテストを作成する
    - **Property 13: 分化プロセスのイベント記録** — *For any* 分化プロセス、各ステップの進行状況がイベントとして記録される
    - **Property 14: 分化完了サマリー** — *For any* 完了した分化、ステータスにサマリーが記録される
    - **Validates: Requirements 9.1, 9.2, 9.4**

- [x] 10. kind クラスタ管理とセットアップスクリプト
  - [x] 10.1 KindClusterManager を `src/differentiation/kind_manager.py` に実装する
    - `cluster_exists()`: クラスタ存在確認
    - `create_cluster()`: クラスタ作成
    - `delete_cluster()`: クラスタ削除
    - `load_image()`: コンテナイメージのロード
    - `health_check()`: クラスタ健全性確認
    - `apply_manifests()`: マニフェスト適用
    - クラスタ不在時のエラーハンドリング
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

  - [x] 10.2 セットアップスクリプトを作成する
    - `scripts/setup_kind.sh`: kind クラスタ作成 + CRD 登録 + OPA/Prometheus デプロイ
    - `scripts/teardown_kind.sh`: kind クラスタ削除
    - _Requirements: 6.1, 6.2, 6.3_

- [x] 11. サンプルアプリケーション生成
  - [x] 11.1 SampleAppGenerator を `src/differentiation/sample_app.py` に実装する
    - `generate_app_code()`: FastAPI アプリケーションコード生成（/health + CRUD エンドポイント）
    - `generate_dockerfile()`: Dockerfile 生成
    - `build_image()`: Docker イメージビルド
    - 環境変数による設定サポート
    - _Requirements: 8.1, 8.2, 8.3, 8.4_

  - [ ]* 11.2 サンプルアプリのプロパティテストを作成する
    - **Property 12: サンプルアプリの必須エンドポイント** — *For any* 生成されたアプリコード、/health エンドポイントのルート定義が含まれる
    - **Validates: Requirements 8.2**

- [x] 12. 遺伝子テンプレートと分化ポリシーの作成
  - [x] 12.1 デフォルト遺伝子テンプレートを `templates/genetic_blueprint.yaml` に作成する
    - 共通基本構造の YAML 定義（リソース制限、セキュリティコンテキスト、プローブ、監視設定）
    - テンプレート変数（サービス名、namespace、ポート番号）のプレースホルダー
    - _Requirements: 1.1, 1.2, 1.4_

- [x] 13. Meta Controller の拡張と統合
  - [x] 13.1 MetaController にライフサイクル管理と分化エンジンを統合する
    - `__init__()` に DifferentiationEngine と LifecycleManager の依存注入を追加
    - `reconcile()` を拡張: Lifecycle_Phase に応じて分化プロセスまたは通常制御ループを実行
    - Stem フェーズ: 分化プロセス開始
    - Embryo フェーズ: リソース作成の監視
    - Infant フェーズ: 短間隔（30秒）の制御ループ + 安定サイクル追跡
    - Adult フェーズ: 通常間隔（60秒）の制御ループ
    - 分化関連のステータスフィールド更新（currentLifecyclePhase、differentiationPlanRef、createdResources、lastTransitionTime）
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 9.2, 9.3_

  - [ ]* 13.2 制御ループ統合のプロパティテストを作成する
    - **Property 10: 安定サイクルによる Adult 遷移** — *For any* Infant フェーズの Living_Service、N 回安定で Adult に遷移
    - **Property 11: ライフサイクルに応じた制御ループ間隔** — *For any* Living_Service、Infant=30秒、Adult=60秒
    - **Validates: Requirements 7.3, 7.4**

- [x] 14. kopf ハンドラの拡張と main.py の更新
  - [x] 14.1 kopf ハンドラと main.py を更新する
    - `_get_controller()` に GeneticBlueprint、LifecycleManager、DifferentiationEngine の初期化を追加
    - `on_create` ハンドラ: 新規 LivingService 作成時に Stem フェーズ設定 + 分化プロセス開始
    - `on_timer` ハンドラ: Lifecycle_Phase に応じた間隔調整
    - CRD ステータスの分化関連フィールド更新
    - _Requirements: 2.2, 7.1, 7.2, 9.3_

- [x] 15. 最終チェックポイント - 全テスト通過確認
  - Ensure all tests pass, ask the user if questions arise.

## 備考

- `*` マーク付きのタスクはオプション（テスト関連）であり、スキップ可能
- 各タスクは特定の要件にトレース可能
- チェックポイントで段階的に品質を確認
- プロパティテストは Hypothesis ライブラリを使用し、最低 100 イテレーション実行
- 既存のフェーズ1コンポーネントを拡張する形で実装（既存テストが壊れないよう注意）
- kind クラスタ関連の統合テストは実際のクラスタが必要なため、CI 環境では条件付き実行を推奨
