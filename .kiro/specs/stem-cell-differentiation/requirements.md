# 要件定義書: 幹細胞分化（Stem Cell Differentiation）

## はじめに

本機能は、LSaaS の中核理念である「幹細胞モデル」を実装する。Living_Service が最小限の状態（目的とエネルギー予算のみ）から出発し、**遺伝子（Genetic_Blueprint）に基づく共通基本構造**を構築した上で、Brain（LLM）が目的に応じたビジネスロジックやリソース構成の差別化を行い、実際の Kubernetes クラスタ（kind）上で動作するサービスへと分化するプロセスを実現する。

生物の幹細胞が DNA に記された設計図に沿って基本的な細胞構造（細胞膜、核、ミトコンドリア等）を共通で持ちつつ、環境シグナルに応じて特定の機能を持つ細胞へ分化するように、Living_Service も以下の二層構造で分化する：

- **遺伝子層（Genetic_Blueprint）**: あらゆるサービスに共通して必要な基本構造（K8s Deployment、Service、ヘルスチェック、監視設定、ログ収集、リソース制限、セキュリティポリシー等）
- **分化層（Differentiation_Layer）**: 目的に応じて異なるビジネスロジック、コンテナイメージ、リソース構成、エンドポイント設計、環境変数等

ライフサイクルは生物の成長過程を模倣する：
- **幹細胞期（Stem）**: 目的と予算のみ。遺伝子は持つがインフラ構造はまだない。
- **胎児期（Embryo）**: 遺伝子に基づく共通構造 + Brain による差別化設計を自動構築。
- **幼児期（Infant）**: フィードバックループ開始、頻繁な調整。
- **成体期（Adult）**: 安定した自律運用。

本機能は既存の LSaaS フェーズ1（インメモリ PoC）を拡張し、実際の kind クラスタ上でのリソース作成・管理を実現する。

> 理念の詳細については #[[file:docs/philosophy.md]] を参照。
> 既存の要件については #[[file:.kiro/specs/lsaas/requirements.md]] を参照。

## 用語集

- **Living_Service**: LSaaS における管理単位。遺伝子と目的を持ち、環境から影響を受け、制約内で進化する生命的サービスエンティティ
- **Brain**: LLM を活用した認知・意思決定層。目的を分析し、遺伝子に基づく共通構造の上に差別化要素を設計する
- **Body**: Kubernetes リソースの永続構造層。設計に基づき実際の K8s リソースを作成・管理する
- **Nervous_System**: Prometheus ベースの観測層。メトリクスを収集しフィードバックを提供する
- **Immune_System**: OPA ベースの制約エンジン。分化プロセスの安全性を保証する
- **Meta_Controller**: 4層を統合する Kubernetes Operator（kopf）
- **Lifecycle_Phase**: Living_Service のライフサイクルフェーズ（Stem / Embryo / Infant / Adult）
- **Genetic_Blueprint**: 遺伝子設計図。あらゆるサービスに共通して必要な基本構造の定義（K8s Deployment テンプレート、Service 定義、ヘルスチェック、監視設定、ログ収集、リソース制限、セキュリティコンテキスト等）
- **Differentiation_Plan**: Brain が生成する分化計画。遺伝子の共通構造をベースに、目的に応じた差別化要素（ビジネスロジック、コンテナイメージ、リソース構成、エンドポイント設計等）を定義する
- **Kind_Cluster**: ローカル開発用の Kubernetes クラスタ（Kubernetes in Docker）
- **Sample_App**: 分化の結果として作成されるサンプルアプリケーション（例: FastAPI REST API）
- **Health_Check**: 構築されたインフラの健全性を確認するプロセス
- **Readiness_Gate**: 各ライフサイクルフェーズから次のフェーズへ遷移するための条件
- **Common_Infrastructure**: 遺伝子に定義された、全サービス共通の基盤要素（監視、ログ、ヘルスチェック、セキュリティ等）

## 要件

### 要件 1: 遺伝子設計図（Genetic Blueprint）

**ユーザーストーリー:** インフラエンジニアとして、あらゆるサービスに共通して必要な基本構造を「遺伝子」として定義したい。それにより、全ての Living Service が一貫した基盤品質を持ちつつ、目的に応じた差別化が可能になる。

#### 受け入れ基準

1. THE System SHALL Genetic_Blueprint を定義し、以下の共通基本構造を含む：K8s Deployment テンプレート（リソース制限、セキュリティコンテキスト、ライブネスプローブ、レディネスプローブ）、Service 定義、監視設定（Prometheus メトリクスエンドポイント）、ログ収集設定、基本的なネットワークポリシー
2. THE Genetic_Blueprint SHALL YAML 形式のテンプレートファイルとして管理され、バージョン管理可能である
3. WHEN Living_Service が作成された場合、THE Meta_Controller SHALL Genetic_Blueprint を読み込み、共通基本構造のベースとして使用する
4. THE Genetic_Blueprint SHALL テンプレート変数（サービス名、namespace、ポート番号等）をサポートし、分化時に具体的な値で置換される
5. THE Genetic_Blueprint SHALL JSON 形式でシリアライズおよびデシリアライズする機能を提供する
6. FOR ALL 有効な Genetic_Blueprint オブジェクト、シリアライズしてからデシリアライズした結果は元のオブジェクトと等価である（ラウンドトリップ特性）

### 要件 2: ライフサイクルフェーズ管理

**ユーザーストーリー:** インフラエンジニアとして、Living Service のライフサイクルフェーズ（Stem → Embryo → Infant → Adult）を管理したい。それにより、サービスの成長段階を追跡し、各段階に応じた振る舞いを制御できる。

#### 受け入れ基準

1. THE Living_Service CRD SHALL Lifecycle_Phase フィールドを持ち、Stem / Embryo / Infant / Adult のいずれかの値を保持する
2. WHEN Living_Service が新規作成され、目的（purpose）とエネルギー予算（energy）のみが指定された場合、THE Meta_Controller SHALL Lifecycle_Phase を Stem に設定する
3. WHEN Lifecycle_Phase が Stem から Embryo へ遷移する場合、THE Meta_Controller SHALL Differentiation_Plan が存在し、Immune_System の承認を得ていることを確認する
4. WHEN Lifecycle_Phase が Embryo から Infant へ遷移する場合、THE Meta_Controller SHALL 基本インフラ（Deployment、Service）が Running 状態であることを確認する
5. WHEN Lifecycle_Phase が Infant から Adult へ遷移する場合、THE Meta_Controller SHALL メトリクス収集が正常に動作し、直近の制御ループが安定していることを確認する
6. THE Meta_Controller SHALL Lifecycle_Phase の遷移を Evolution_History に記録する
7. IF Lifecycle_Phase の遷移条件を満たさない場合、THEN THE Meta_Controller SHALL 遷移を拒否し、不足条件の詳細をイベントとして記録する

### 要件 3: 目的分析と分化計画生成（Brain による差別化設計）

**ユーザーストーリー:** インフラエンジニアとして、Living Service に目的（例:「ユーザー認証 REST API の提供」）を与えると、Brain が遺伝子の共通構造をベースに、目的に応じた差別化要素を自律的に設計してほしい。それにより、共通品質を保ちつつ目的特化のインフラが自動設計される。

#### 受け入れ基準

1. WHEN Living_Service が Stem フェーズにある場合、THE Brain SHALL 目的（purpose）を分析し、Genetic_Blueprint の共通構造をベースとした Differentiation_Plan を生成する
2. THE Differentiation_Plan SHALL 以下の差別化要素を含む：コンテナイメージ、アプリケーション固有の環境変数、エンドポイント設計（パス、メソッド）、アプリケーション固有のリソース要件（CPU/メモリの調整）
3. THE Differentiation_Plan SHALL Genetic_Blueprint の共通構造（監視、ヘルスチェック、セキュリティ等）を継承し、上書きではなくマージする形で差別化要素を追加する
4. WHEN Brain が Differentiation_Plan を生成した場合、THE Brain SHALL 計画に必要なエネルギー見積もりを含める
5. WHEN Brain が Differentiation_Plan を生成した場合、THE Brain SHALL 計画の根拠（目的の解釈、選択した技術スタックの理由）を構造化されたログとして出力する
6. IF LLM API への接続が失敗した場合、THEN THE Brain SHALL Genetic_Blueprint の共通構造のみを使用したデフォルト最小構成をフォールバックとして使用する
7. THE Differentiation_Plan SHALL JSON 形式でシリアライズおよびデシリアライズする機能を提供する
8. FOR ALL 有効な Differentiation_Plan オブジェクト、シリアライズしてからデシリアライズした結果は元のオブジェクトと等価である（ラウンドトリップ特性）

### 要件 4: インフラ自動構築（Body による分化実行）

**ユーザーストーリー:** インフラエンジニアとして、Differentiation_Plan に基づいて、Body が遺伝子の共通構造と差別化要素を組み合わせた実際の Kubernetes リソースを自動的に作成してほしい。それにより、設計から実装までが自動化される。

#### 受け入れ基準

1. WHEN Differentiation_Plan が Immune_System に承認された場合、THE Body SHALL Genetic_Blueprint の共通構造と Differentiation_Plan の差別化要素をマージし、kind クラスタ上に K8s リソース（Deployment、Service、ConfigMap 等）を作成する
2. WHEN Body が K8s リソースを作成する場合、THE Body SHALL 各リソースの作成結果（成功/失敗）を記録し、失敗したリソースについてはロールバック（作成済みリソースのクリーンアップ）を実行する
3. WHEN 全ての K8s リソースが正常に作成された場合、THE Body SHALL Lifecycle_Phase を Embryo から Infant へ遷移させるための Readiness_Gate 条件を更新する
4. THE Body SHALL 作成した K8s リソースの状態（Pod の Running 状態、Service のエンドポイント割り当て）を監視する
5. WHEN K8s リソースの作成中にエラーが発生した場合、THE Body SHALL 作成済みリソースをクリーンアップし、エラーの詳細を Nervous_System に報告する
6. THE Body SHALL kubernetes Python クライアントを使用して kind クラスタの API サーバーと通信する

### 要件 5: 分化プロセスの安全性検証（Immune System）

**ユーザーストーリー:** インフラエンジニアとして、分化プロセスが安全な範囲内で行われることを保証したい。それにより、予期しない危険なリソース作成を防止できる。

#### 受け入れ基準

1. WHEN Differentiation_Plan を受信した場合、THE Immune_System SHALL OPA ポリシーに基づいて計画を評価し、許可または拒否の判定を返却する
2. THE Immune_System SHALL 分化ポリシーとして以下を検証する：リソース制限の妥当性、namespace の制約、コンテナイメージの許可リスト、ポート範囲の制約
3. WHEN Differentiation_Plan が Cost_Envelope を超過する場合、THE Immune_System SHALL 計画を拒否し、超過の詳細を返却する
4. WHEN Immune_System が分化ポリシー違反を検出した場合、THE Immune_System SHALL 違反の詳細（違反したポリシー名、計画内容、拒否理由）を構造化されたレスポンスとして返却する

### 要件 6: kind クラスタのセットアップと管理

**ユーザーストーリー:** インフラエンジニアとして、ローカル環境で kind クラスタを簡単にセットアップし、LSaaS の分化プロセスを実行したい。それにより、実際の K8s 環境で動作確認ができる。

#### 受け入れ基準

1. THE System SHALL kind クラスタの作成・削除を行うセットアップスクリプトを提供する
2. WHEN kind クラスタが作成された場合、THE System SHALL LSaaS CRD（LivingService、EvolutionProposal、EvolutionHistory）をクラスタに登録する
3. WHEN kind クラスタが作成された場合、THE System SHALL OPA サーバーと Prometheus を基本コンポーネントとしてデプロイする
4. THE System SHALL kind クラスタの状態（ノード数、コンポーネント状態）を確認するヘルスチェック機能を提供する
5. IF kind クラスタが存在しない状態で分化プロセスが開始された場合、THEN THE System SHALL エラーメッセージを返却し、セットアップ手順を提示する

### 要件 7: 分化後の制御ループ統合

**ユーザーストーリー:** インフラエンジニアとして、分化が完了した Living Service が既存の制御ループ（観測→判断→制約検証→実行）にシームレスに移行してほしい。それにより、分化後も自律的な進化が継続される。

#### 受け入れ基準

1. WHEN Lifecycle_Phase が Infant に遷移した場合、THE Meta_Controller SHALL Nervous_System による実際の Prometheus メトリクス収集を開始する
2. WHEN Lifecycle_Phase が Infant に遷移した場合、THE Meta_Controller SHALL 既存の制御ループ（観測→判断→制約検証→実行）を実際の K8s リソースに対して実行する
3. WHEN 制御ループが安定して動作し、直近 N 回のサイクルで Degraded 状態が発生しなかった場合、THE Meta_Controller SHALL Lifecycle_Phase を Adult に遷移する
4. THE Meta_Controller SHALL Lifecycle_Phase に応じて制御ループの実行間隔を調整する：Infant は短い間隔（30秒）、Adult は通常間隔（60秒）

### 要件 8: サンプルアプリケーション生成

**ユーザーストーリー:** インフラエンジニアとして、分化プロセスのデモとして、Brain が設計したサンプルアプリケーション（FastAPI REST API）が自動的に構築されることを確認したい。それにより、幹細胞分化の動作を具体的に検証できる。

#### 受け入れ基準

1. WHEN 目的が REST API の提供を含む場合、THE Brain SHALL FastAPI ベースのサンプルアプリケーションの Dockerfile とアプリケーションコードを生成する
2. THE Sample_App SHALL ヘルスチェックエンドポイント（/health）と基本的な CRUD エンドポイントを含む
3. WHEN Sample_App のコンテナイメージがビルドされた場合、THE Body SHALL kind クラスタにイメージをロードし、Deployment として起動する
4. THE Sample_App SHALL 環境変数による設定（ポート番号、ログレベル等）をサポートする

### 要件 9: 分化プロセスの可観測性

**ユーザーストーリー:** インフラエンジニアとして、分化プロセスの進行状況をリアルタイムに確認したい。それにより、問題発生時に迅速に対応できる。

#### 受け入れ基準

1. THE Meta_Controller SHALL 分化プロセスの各ステップ（目的分析、設計生成、ポリシー検証、リソース作成、ヘルスチェック）の進行状況を Kubernetes Event として記録する
2. WHEN 分化プロセスが完了した場合、THE Meta_Controller SHALL 分化の全体サマリー（所要時間、作成リソース数、消費エネルギー）を Living_Service のステータスに記録する
3. THE Living_Service CRD SHALL 分化関連のステータスフィールドを持つ：currentLifecyclePhase、differentiationPlanRef、createdResources リスト、lastTransitionTime
4. WHEN 分化プロセスの任意のステップが失敗した場合、THE Meta_Controller SHALL 失敗の詳細と推奨される対処方法をイベントとして記録する
