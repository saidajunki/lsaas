# 要件定義書: LSaaS（Living System as a Service）

## はじめに

LSaaS は、サービスを静的なコードデプロイメントではなく「生命的存在（Living Entity）」として扱う新しいインフラストラクチャパラダイムである。本 PoC は、Kubernetes 上で生物アナロジーに基づく4層アーキテクチャ（脳・骨格/筋肉・神経系・免疫系）と、それらを統合する Meta Controller を実装し、サービスが環境に適応し自己進化する基盤を構築する。

> 理念の詳細（幹細胞モデル、ライフサイクル、可塑性、エネルギー哲学）については #[[file:docs/philosophy.md]] を参照。

本構想では、Kubernetes が提供する「外部から与えられた Desired State に収束する」モデルを拡張し、**Desired State 自体が可塑的（Plastic）に変化**し得ることを前提とする。すなわち、Meta Controller は観測結果と制約に基づいて構造（Body）を変化させ、その結果が「構造記憶（Structural_Memory）」として残り、次の判断（Brain）にフィードバックされる。

## 用語集

- **Living_Service**: LSaaS における管理単位。状態を持ち、環境から影響を受け、制約内で進化する生命的サービスエンティティ
- **Brain**: LLM を活用した認知・意思決定層。揮発的で永続データを保持せず、状況依存の判断を行う
- **Body**: Kubernetes CRD で表現される永続構造層。設定・構成そのものが過去の判断の記憶として機能する
- **Nervous_System**: OpenTelemetry/Prometheus ベースの分散観測層。各コンポーネントが自己診断能力を持つ
- **Immune_System**: OPA（Open Policy Agent）ベースの制約エンジン。進化可能範囲を定義し、危険な変更をブロックする
- **Meta_Controller**: 4層を統合し、観測→判断→実行→制約検証のループを駆動する Kubernetes Operator
- **Structural_Memory**: 構造記憶。ログや DB ではなく、インフラ構造そのものが過去の判断結果を保持する概念
- **Evolution_Level**: 進化レベル。変更の影響度に応じた3段階の分類（自動許可/提案＋承認/自動禁止）
- **Evolution_Proposal**: Brain が生成する進化提案。変更種別、想定影響、進化レベル、根拠、コスト見積もり等を含む構造化データ
- **Evolution_History**: 進化履歴。Living_Service に対して行われた全ての構造変更の監査可能な記録
- **Energy**: エネルギー。Living_Service の活動に必要なリソース（＝コスト/お金）。人間が割り当て、思考（LLM利用）、監視、修復、構造変更、サーバー管理、外部相談などの全てがこのエネルギーを消費する
- **Energy_Budget**: エネルギー予算。人間が Living_Service に割り当てたエネルギーの総量と消費状況（残量、予備エネルギー、層別内訳など）
- **Cost_Envelope**: コスト上限。Living_Service が消費可能なリソースの上限定義（Energy_Budget の一部）
- **External_Consultation**: 外部相談。Living_Service が自身のエネルギーや能力では解決できない課題を検出した際に、人間や外部専門家に質問・提案を行う機能
- **Kill_Switch**: 安全停止機構。Living_Service を即座に安全な状態に停止させる機構
- **Living_Service_Package**: LSaaS の配布単位。Runtime、契約（API/Event/SLO）、Policy、Cost_Envelope、進化可能範囲、自己修復ロジック、Kill_Switch を含む
- **Service_Contract**: Living_Service の外部契約（API、イベント、SLO/SLA、互換性ポリシー）を記述したメタデータ
- **Service_Link**: Living_Service 間の接続。EventLink（疎結合）、APILink（強結合）、DataShareLink（最強結合・非推奨）を含む
- **Purpose_Model**: 目的の扱い（Fixed / Plastic）。本 PoC では Fixed を基本とする

## 要件

### 要件 1: Living Service カスタムリソース定義

**ユーザーストーリー:** インフラエンジニアとして、Living Service を Kubernetes 上で宣言的に定義したい。それにより、生命的サービスのライフサイクルを Kubernetes ネイティブに管理できる。

#### 受け入れ基準

1. THE Meta_Controller SHALL Living_Service カスタムリソース定義（CRD）を Kubernetes クラスタに登録し、Living_Service リソースの CRUD 操作を可能にする
2. WHEN Living_Service リソースが作成された場合、THE Meta_Controller SHALL リソースのスキーマを検証し、必須フィールド（名前、目的定義、Purpose_Model、進化レベル制約、コスト上限、Kill_Switch）の存在を確認する
3. WHEN 不正なスキーマの Living_Service リソースが送信された場合、THE Meta_Controller SHALL 具体的なバリデーションエラーメッセージを返却する
4. THE Living_Service CRD SHALL 以下のサブリソースを含む：BrainConfig（脳層設定）、BodyState（構造状態）、NervousConfig（神経系設定）、ImmunePolicy（免疫ポリシー）
5. THE Living_Service CRD SHALL Living_Service の現在の状態（Healthy、Evolving、Degraded、Stopped）をステータスフィールドに保持する
6. WHEN Living_Service リソースが作成または更新された場合、THE Meta_Controller SHALL 進化履歴（Evolution_History）にエントリを追加する
7. THE Living_Service CRD SHALL Service_Contract、Living_Service_Package 参照、および Service_Link（任意）を保持できる

### 要件 2: Brain 層（認知・意思決定）

**ユーザーストーリー:** インフラエンジニアとして、Living Service が環境メトリクスに基づいて自律的に判断を行えるようにしたい。それにより、手動介入なしにサービスが最適化される。

#### 受け入れ基準

1. WHEN Nervous_System からメトリクスデータを受信した場合、THE Brain SHALL メトリクスを分析し、構造変更の提案（Evolution Proposal）を生成する
2. THE Brain SHALL 揮発的に動作し、永続的な状態を自身に保持しない（判断に必要なコンテキストは Body の Structural_Memory から取得する）
3. WHEN Brain が Evolution Proposal を生成した場合、THE Brain SHALL 提案に進化レベル（Level 1/2/3）を付与する
4. WHEN Brain が判断を行った場合、THE Brain SHALL 判断の根拠（使用したメトリクス、推論過程）を構造化されたログとして出力する
5. IF LLM API への接続が失敗した場合、THEN THE Brain SHALL フォールバックとして現状維持（no-op）の判断を返却し、エラーを Nervous_System に報告する

### 要件 3: Body 層（構造記憶）

**ユーザーストーリー:** インフラエンジニアとして、Living Service の構造そのものが過去の判断結果を記憶として保持するようにしたい。それにより、サービスの進化の経緯を構造から読み取れる。

#### 受け入れ基準

1. WHEN Evolution Proposal が承認された場合、THE Body SHALL Kubernetes リソース（Deployment、HPA、ConfigMap 等）に対して構造変更を適用する
2. WHEN 構造変更が適用された場合、THE Body SHALL 変更前後の状態スナップショットを Evolution_History に記録する
3. THE Body SHALL 各構造変更にメタデータ（変更理由、トリガーとなったメトリクス、タイムスタンプ）を付与する
4. WHEN 構造変更の適用に失敗した場合、THE Body SHALL 変更前の状態にロールバックし、失敗の詳細を Nervous_System に報告する
5. THE Body SHALL 構造状態を JSON 形式でシリアライズおよびデシリアライズする機能を提供する
6. FOR ALL 有効な構造状態オブジェクト、シリアライズしてからデシリアライズした結果は元のオブジェクトと等価である（ラウンドトリップ特性）

### 要件 4: Nervous System 層（観測・状態共有）

**ユーザーストーリー:** インフラエンジニアとして、Living Service の全コンポーネントの状態をリアルタイムに観測したい。それにより、サービスの健全性を継続的に把握できる。

#### 受け入れ基準

1. THE Nervous_System SHALL OpenTelemetry を使用して各層（Brain、Body、Immune_System）からメトリクスを収集する
2. WHEN メトリクスが収集された場合、THE Nervous_System SHALL Prometheus 互換フォーマットでメトリクスを公開する
3. THE Nervous_System SHALL 以下のメトリクスを収集する：CPU 使用率、メモリ使用率、リクエストレイテンシ、エラー率、進化実行回数
4. WHEN メトリクスが定義された閾値を超過した場合、THE Nervous_System SHALL Brain にアラートイベントを送信する
5. IF メトリクス収集対象のコンポーネントが応答しない場合、THEN THE Nervous_System SHALL コンポーネントの状態を Degraded としてマークし、Meta_Controller に通知する

### 要件 5: Immune System 層（制約エンジン）

**ユーザーストーリー:** インフラエンジニアとして、Living Service の進化が安全な範囲内でのみ行われることを保証したい。それにより、予期しない危険な変更を防止できる。

#### 受け入れ基準

1. WHEN Evolution Proposal を受信した場合、THE Immune_System SHALL OPA ポリシーに基づいて提案を評価し、許可または拒否の判定を返却する
2. THE Immune_System SHALL 進化レベルに応じた制約を適用する：Level 1 は自動許可、Level 2 は提案として記録し承認待ち、Level 3 は自動拒否する
3. WHEN Evolution Proposal が Cost_Envelope を超過する場合、THE Immune_System SHALL 提案を拒否し、超過の詳細を返却する
4. WHEN Immune_System がポリシー違反を検出した場合、THE Immune_System SHALL 違反の詳細（違反したポリシー名、提案内容、拒否理由）を構造化されたレスポンスとして返却する
5. THE Immune_System SHALL Rego ポリシーファイルを解析し、ポリシー評価に使用する
6. FOR ALL 有効な Rego ポリシー、ポリシーをフォーマットしてから再解析した結果は元のポリシーと等価な評価結果を返す（ラウンドトリップ特性）
7. THE Immune_System SHALL Evolution_Proposal を再分類し、進化レベルの自己申告（Brain 付与）と整合しない場合はより厳しいレベルを適用する

### 要件 6: Meta Controller（統合制御）

**ユーザーストーリー:** インフラエンジニアとして、4層（Brain、Body、Nervous System、Immune System）が協調して動作する統合制御ループを実現したい。それにより、Living Service が自律的に進化サイクルを実行できる。

#### 受け入れ基準

1. THE Meta_Controller SHALL 以下の制御ループを実行する：観測（Nervous_System からメトリクス取得）→ 判断（Brain に分析依頼）→ 制約検証（Immune_System でポリシーチェック）→ 実行（Body で構造変更適用）
2. WHEN Living_Service リソースの Reconcile イベントが発生した場合、THE Meta_Controller SHALL 制御ループを1サイクル実行する
3. WHEN 制御ループの任意のステップが失敗した場合、THE Meta_Controller SHALL 失敗したステップを記録し、Living_Service のステータスを Degraded に更新する
4. THE Meta_Controller SHALL 制御ループの各ステップの実行結果をイベントとして Kubernetes Event に記録する
5. WHEN Kill_Switch が発動された場合、THE Meta_Controller SHALL 進行中の全ての進化プロセスを中断し、Living_Service を安全な状態で停止する

### 要件 7: 進化履歴と監査

**ユーザーストーリー:** インフラエンジニアとして、Living Service の全ての進化の履歴を追跡・監査したい。それにより、サービスの変遷を理解し、問題発生時に原因を特定できる。

#### 受け入れ基準

1. THE Evolution_History SHALL 全ての構造変更を時系列順に記録する
2. WHEN Evolution_History にエントリが追加された場合、THE Evolution_History SHALL エントリに一意の ID、タイムスタンプ、変更種別、変更内容、トリガー情報を含める
3. THE Evolution_History SHALL 特定の時点の構造状態スナップショットを取得する機能を提供する
4. WHEN Evolution_History を JSON 形式でエクスポートした場合、THE Evolution_History SHALL インポートにより元の履歴データを復元可能とする（ラウンドトリップ特性）


### 要件 8: エネルギー管理（コスト＝生命エネルギー）

**ユーザーストーリー:** インフラエンジニアとして、Living Service にエネルギー（コスト予算）を割り当て、サービスがそのエネルギー内で自律的に思考・監視・修復・構造管理を行えるようにしたい。それにより、コストを生命のエネルギーとして管理し、過剰消費を防止できる。

エネルギーが多いほど、より大きな Body（常時コストの大きい構造）を維持でき、次にどう拡張していくか（進化の作戦）を考える余力も増える。一方でエネルギーが不足すると、改善よりも生存を優先し、監視と自己修復を中心とした振る舞いへ移行する。

#### 受け入れ基準

1. WHEN 人間が Living_Service にエネルギー（Energy_Budget）を割り当てた場合、THE Meta_Controller SHALL エネルギー総量を Living_Service のステータスに記録し、各層の消費追跡を開始する
2. THE Meta_Controller SHALL エネルギー消費を層別（Brain の LLM 利用コスト、Body のインフラコスト、Nervous_System の監視コスト）に追跡する
3. WHEN Brain が判断を行う場合、THE Brain SHALL 判断に必要な LLM 呼び出しコストを事前に見積もり、残りエネルギーで実行可能か確認してから実行する
4. WHEN 外部から追加要望（新機能要求、構造変更要求）を受信した場合、THE Brain SHALL 必要なエネルギーを見積もり、現在の残りエネルギーで対応可能か判定する
5. WHEN 追加要望に必要なエネルギーが残りエネルギーを超過する場合、THE Brain SHALL エネルギー追加の提案（必要量、理由、期待される効果）を人間に提示する
6. WHILE エネルギー残量が定義された警告閾値（＝生命維持のための予備エネルギー）を下回っている間、THE Meta_Controller SHALL 進化活動を最小限（監視と自己修復のみ）に制限する
7. THE Energy_Budget SHALL エネルギーの割り当て量、消費量、残量、消費内訳を JSON 形式でシリアライズおよびデシリアライズする機能を提供する
8. THE Meta_Controller SHALL エネルギー残量、層別消費内訳、および直近の推定消費ペースを Living_Service のステータスとして公開する
9. WHEN THE System が「思考（LLM）」「監視設定変更」「修復」「構造変更」を実行する前に、THE System SHALL 操作のエネルギー消費見積もりを算出し、見積もりが可用エネルギーを超える場合は実行を抑止する
10. WHEN エネルギー残量が枯渇した場合、THE Meta_Controller SHALL Living_Service を安全状態（Degraded または Stopped）へ遷移させ、外部へ通知する

### 要件 9: 外部相談（自律的な専門家相談）

**ユーザーストーリー:** インフラエンジニアとして、Living Service が自身の能力やエネルギーでは解決できない課題を検出した際に、自律的に人間や外部専門家に相談を投げかけるようにしたい。それにより、サービスが自身の限界を認識し、適切な支援を求められる。

#### 受け入れ基準

1. WHEN Brain が課題を分析した結果、自身のエネルギーや能力では解決できないと判断した場合、THE Brain SHALL External_Consultation リクエストを生成する
2. WHEN External_Consultation リクエストが生成された場合、THE Brain SHALL 相談内容に以下を含める：課題の概要、自身で試みた分析結果、必要な専門領域（セキュリティ、マーケティング、アーキテクチャ等）、推定される追加エネルギー
3. THE Brain SHALL 課題が自身のエネルギーで解決可能か、追加エネルギーが必要か、外部の人材・専門知識が必要かを分類する
4. WHEN External_Consultation への回答を受信した場合、THE Brain SHALL 回答内容を Structural_Memory に記録し、次回以降の判断に活用する
5. IF External_Consultation リクエストに一定期間回答がない場合、THEN THE Brain SHALL リマインダーを送信し、暫定的な対処方針を提案する
6. WHILE External_Consultation が未回答である間、THE Meta_Controller SHALL 関連する高リスクな変更（例: Level 2/3相当）を実行せず、暫定方針（no-op または安全側の最小変更）にフォールバックする
7. WHEN External_Consultation の回答を受信した場合、THE Brain SHALL 回答に基づき必要ならエネルギー追加提案または Evolution_Proposal を更新して再提示する

### 要件 10: 可塑性（進化レベルと変更種別）

**ユーザーストーリー:** インフラエンジニアとして、Living Service の「進化可能範囲」を明示し、可塑性が無制限に暴走しないようにしたい。それにより、安全性と自律性の両立ができる。

#### 受け入れ基準

1. THE Living_Service SHALL Evolution_Level を Level 1/2/3 の3段階で表現する
2. THE Immune_System SHALL 変更種別と Evolution_Level の対応表をポリシーとして定義できる
3. THE System SHALL Level 1 の変更種別として少なくとも以下を扱う：スケール変更、キャッシュ調整、リトライ最適化、並列度調整
4. THE System SHALL Level 2 の変更種別として少なくとも以下を扱う：依存更新、DB スキーマ変更、アーキテクチャ小変更
5. THE System SHALL Level 3（自動禁止）の変更種別として少なくとも以下を扱う：IAM 拡張、データ外部送信（Egress）、コスト急増可能変更、セキュリティ境界変更
6. WHEN Level 2 の Evolution_Proposal が生成された場合、THE Meta_Controller SHALL 提案を保存し、明示的な承認が得られるまで実行しない

### 要件 11: パッケージ化（配布・インストール）

**ユーザーストーリー:** プラットフォームエンジニアとして、「可塑性のある生き物」をパッケージとして配布し、クラウド上で“存在”として起動したい。それにより、再利用可能で移植可能な Living_Service を構築できる。

#### 受け入れ基準

1. THE Meta_Controller SHALL Living_Service_Package の構成要素を定義する：Runtime、Service_Contract、ImmunePolicy、Cost_Envelope、進化可能範囲定義、自己修復ロジック、Kill_Switch
2. WHEN Living_Service_Package がインストールされた場合、THE Meta_Controller SHALL パッケージに含まれるマニフェストとポリシーを適用し、Living_Service を起動可能な状態にする
3. THE Meta_Controller SHALL パッケージインストール手順を冪等に実行する（同一パッケージを複数回適用しても結果が安定する）
4. WHEN パッケージがアンインストールされた場合、THE Meta_Controller SHALL 関連リソースを安全にクリーンアップする（データ保持ポリシーに従う）

### 要件 12: 複数存在の接続（Service_Link）

**ユーザーストーリー:** インフラエンジニアとして、複数の Living_Service を接続しつつ、切断可能な構造を維持したい。それにより、依存の絡まりを避けながらシステム全体を組み立てられる。

#### 受け入れ基準

1. THE System SHALL Service_Link として EventLink / APILink / DataShareLink の3種を定義する
2. THE System SHOULD EventLink（疎結合）を推奨し、DataShareLink（最強結合・非推奨）が作成される場合は THE Immune_System SHALL 明示的な管理者許可を要求する
3. WHEN Service_Link が作成された場合、THE Meta_Controller SHALL 接続に必要な権限・ネットワーク・イベントルーティング設定を適用する
4. WHEN Service_Link が削除された場合、THE Meta_Controller SHALL 接続を切断し、依存リソースをクリーンアップする

### 要件 13: 進化の可逆性とスナップショット

**ユーザーストーリー:** インフラエンジニアとして、進化が不可逆であっても監査・復元のために構造スナップショットを保持したい。それにより、問題発生時に過去状態へ安全に戻せる。

#### 受け入れ基準

1. THE Body SHALL 各進化の前後で構造状態スナップショットを保持する
2. THE Meta_Controller SHALL スナップショット保持数または保持期間を設定可能とする
3. WHEN 管理者がロールバックを要求した場合、THE Meta_Controller SHALL 指定したスナップショットへ復元を試み、結果を Evolution_History に記録する

### 要件 14: 目的モデル（Purpose_Model）

**ユーザーストーリー:** インフラエンジニアとして、目的（ゴール）の扱いを定義し、当面は「目的固定型」で安全に運用したい。それにより、自己進化が目的の逸脱を起こさないようにできる。

#### 受け入れ基準

1. THE Living_Service CRD SHALL Purpose_Model を Fixed / Plastic として表現する
2. THE Meta_Controller SHALL 本 PoC のデフォルトを Purpose_Model=Fixed とする
3. WHEN Purpose_Model=Fixed の Living_Service に対して目的の変更が提案された場合、THE Immune_System SHALL Level 3 として扱い自動拒否する（明示的な管理者操作を除く）
