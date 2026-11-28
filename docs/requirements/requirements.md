# 要件整理・制約

## 1. 対象

サービスAがサービスB本番へ送るHTTP APIを、中継基盤で受信する。中継基盤は本番へ同期転送し、その本番レスポンスだけをサービスAへ返す。認証済みでミラーリング対象のリクエストだけを、個人情報を決定的に変換してSQS FIFOへ登録し、Lambda②がUATへ非同期転送する。

## 2. 機能要件

| ID | 要件 | Phase | 判定条件 |
|---|---|---|---|
| FR-001 | サービスAはNext.js画面からユーザーCRUDを実行する | 1 | 直接接続で登録・一覧・取得・更新・削除が成功 |
| FR-002 | サービスBは本番/UATで同一コードベースを使う | 1 | 環境設定と認証情報だけが異なる |
| FR-003 | Private REST API Gatewayで汎用プロキシを提供する | 3 | HTTP method/path/query/許可ヘッダー/bodyを契約どおり転送 |
| FR-004 | Lambda①は本番APIへ同期転送する | 3 | 本番レスポンスをサービスAへ返し、UAT応答を混入しない |
| FR-005 | AppConfigでroute単位のミラーリングを制御する | 5 | 未登録/無効/取得・署名・schema・期限検証失敗はUAT転送なし。last-known-goodは実行に使わない |
| FR-006 | SQS FIFOでUAT転送を非同期化する | 4 | 同一MessageGroup内の順序、異なるGroupの並列性、マスキング済みpayloadの512KiB制限を確認 |
| FR-007 | Lambda②はUATへ転送し、失敗を分類する | 4 | 408/425/429/5xx/timeoutを再試行し、永久失敗を隔離 |
| FR-008 | DLQ/failure queueから手動再送できる | 4/5 | 再送権限・監査・冪等性を確認 |
| FR-009 | Lambda③がPrimary/Secondaryを個別監視する | 6 | 中継障害と本番障害を区別できる |
| FR-010 | Route 53 Private Hosted ZoneでFailoverする | 6 | 同一DNS名のPrimary/Secondaryを切替え、RTOを実測 |
| FR-011 | 構造化ログ・CloudWatch/SNS/Dashboardを提供する | 5 | Correlation IDで処理経路を追跡 |
| FR-012 | Fault Injectionをハンズオン専用にする | 8 | 本番とは別の検証AWSアカウントのみで実行し、本番ARNへの操作はSCP/IAMで拒否。非認証・期限切れ起動不可 |
| FR-013 | ミラー対象payloadのサイズを制限する | 3/4 | マスキング後のUTF-8 JSON本文とMessageAttributes合計が512KiB以下だけをSQSへ登録し、超過時は本番応答を優先して隔離 |

## 3. 非機能要件

| ID | 要件 | 設計上の扱い |
|---|---|---|
| AV-001 | 中継障害RTO目標1分、最大5分 | HA検証プロファイルではProd `/health`まで確認するPrivate Endpoint Health Check（10秒、閾値2）を使い、障害注入から認証付き新規API成功までを測定。低コストラボでは合否判定しない |
| AV-002 | 欠損原因をCorrelation ID単位で識別 | 永続台帳は作らず、`prodAccepted`/`sqsSent`/UATDB/DLQのイベント集合で突合。Outbox対象外のためミラーRPOはベストエフォート |
| AV-003 | UAT障害を本番へ波及させない | SQS、Lambda②Reserved/MaximumConcurrency、短い同期待ち時間 |
| AV-004 | UAT重複を業務効果1回にする | 変更系ミラー対象はIdempotency-Key必須。UAT DBのUNIQUE制約と同一トランザクション。FIFOだけに依存しない |
| AV-005 | transientのみ最大3 retry | 408/425/429/500/502/503/504/timeoutをtransientとし、Lambda②内のHTTP試行を初回含む最大4回、overall deadline 27秒。予期しないhandler errorだけSQS受信を最大2回まで保護再受信するが、guardがESMを停止し、業務HTTP試行を増やさない。SQS receive countとHTTP試行回数を分離記録 |
| PF-001 | 本番p95増加目標300ms以内 | ベースラインをPhase 1で計測し、同期本番転送とSQS登録待ちの寄与を別計測 |
| PF-002 | UAT連携p95 5秒以内 | Lambda①受信時刻からUAT受信/完了までをCorrelation IDで測定 |
| PF-003 | 同一リソース順序維持 | MessageGroupId=32文字のマスキング済みresource key。業務順序を要求するrouteはService AのsequenceとUATのversion検証を必須とし、failure queue/DLQ発生後はGroupをblockedとして手動再送完了まで後続を合格扱いにしない。sequence契約のないrouteはSQS到着順のみを保証範囲として明示承認する |
| PF-004 | UAT負荷制御 | FIFO、BatchSize、MaximumConcurrency、ReservedConcurrency、滞留アラーム |
| SE-001 | PIIをSQSへ生で入れない | allowlist policy、HMAC-SHA256、Authorization除去、失敗時fail-closed |
| SE-002 | 本番/UAT認証情報分離 | Lambda①は本番認証/HMAC、Lambda②はUAT認証だけ取得 |
| SE-003 | 機密情報をログに出さない | body/token/password/HMAC key/PII URLを禁止 |
| OP-001 | Critical/Warning/Infoを通知 | CloudWatch Alarm/SNS/Dashboard、低トラフィック時のp95の扱いを明記 |
| OP-002 | CodeDeployなしで安全なデプロイ | ECS標準更新、Lambda Version/Alias weighted routing、GitHub Actions手動承認/自動ロールバック |
| OP-003 | 登録とUAT転送を独立停止 | `mirroringEnabled`、`sqsEnqueueEnabled`、`uatForwardingEnabled`、Event Source Mappingの実効条件を固定。UAT停止はbuffer-onlyを標準とし、保持期限リスクで停止継続を再承認 |
| CO-001 | 月額3,000円暫定予算 | 常時HA構成では不成立。短時間稼働/削除手順/予算通知を必須とする |

## 4. 制約・非目的

- サービスAはPhase 1で固定した後に変更しない。ミラーリング実装を持たせない。
- 独自ドメイン購入、Vercel実デプロイ、CodeDeploy、EKS、Terraform、Kafka、Outbox、自動結果比較基盤は対象外。
- RDSは本番/UATで別インスタンス。RDS共有、公開、実個人情報の使用は禁止。
- Route 53はHTTPプロキシではない。DNS TTL、接続再利用、クライアントのキャッシュによりRTOは変動する。
- Lambdaのレスポンス返却後に未完了の非同期処理を残す実装は禁止。SQS登録はbounded timeoutまで待って結果を確定する。
- Service Bは中継経由・Failover時の直接ALB経由の両方でBearer認証を必須にする。Service BのProd/UAT taskは各環境のvalidator Secretを参照し、Lambda①/②の認証済み状態を信頼しない。Service Aのブラウザへ本番Secretを配信しない。
- 変更系のミラー対象routeはService Aが生成するUUID v4 `Idempotency-Key`を必須にする。未指定・不正形式はRelay/Service B双方で拒否する。
- Fault Injectionは本番とは別の専用検証アカウント、対象ARN allowlist、SCP/IAM Deny、承認、期限、CloudTrail監査を必須とする。

## 5. 今回の検証プロファイル（本番想定との差分）

月額3,000円の制約を踏まえ、AWS上のハンズオンは常時稼働の高可用性構成ではなく、次の低コストプロファイルを候補とする。ただし、Application Load Balancerは異なる2つのAZのサブネットを要求するため、完全なシングルAZにはできない。各AZにターゲットを置くのは空AZを避けるための本プロファイルの選択であり、HAを意味しない。

- 各VPCはAZ-a/AZ-bのサブネットを作成する。
- Internal ALBは2AZで構成する。
- Service A、Service B本番、Service B UATは各1タスクをAZ-a/AZ-bへ1台ずつ配置する。
- RDSはDB subnet groupを2AZとするが、DBインスタンスはSingle-AZとする。
- Interface VPC Endpointは原則1AZだけに配置し、Endpoint障害時の可用性を検証対象外とする。
- NAT Gateway、RDS Multi-AZ、Private CAは採用しない。ECSの各AZ 1タスクはALBの空AZを避けるための最小配置であり、余剰タスクではない。

このプロファイルは「ALBの作成要件を満たす最小構成」であり、AZ障害に耐えるHA構成ではない。実運用想定では、ECSタスク、Interface Endpoint、RDSを2AZ以上へ冗長化する。

## 6. 要件の矛盾・実装前に承認が必要な事項

| ID | 内容 | 推奨案 | 承認/実測 |
|---|---|---|---|
| C-001 | 1分間隔・連続2回失敗とRTO1分は同時成立しない | HA検証ではPrivate Endpoint Health Check 10秒・閾値2を採用候補として固定。Lambda③は診断用。RTOは障害注入から新規認証API成功までを実測 | Phase 6でAWS上の実測が必要 |
| C-002 | `example.internal`に公開ACM証明書は発行できない | ラボCA証明書をACMへインポートし、サービスAにCAを配布。実運用は既存PKI/AWS Private CAを別見積 | 証明書運用方針の承認が必要 |
| C-003 | 月額3,000円と3VPC/ALB/RDS/Endpoint常時稼働は不成立 | Phase 1はDocker、AWSは時間課金の短時間検証。今回のAWSはALB制約対応の低コストプロファイル、常時HAは別予算 | 予算または構成プロファイルの承認が必要 |
| C-004 | サーバー生成IDをPOST後にマスクするには応答依存になる | ハンズオンのPOSTはクライアント生成UUID v4 `id`と`Idempotency-Key`を必須にする。既存APIで不可なら専用IDマッピング設計を追加 | Phase 1契約確認が必要 |
| C-005 | 30秒遅延はAPI Gateway同期制約に近い | 同期経路の障害注入は8/15/25秒、30秒はUAT非同期の試験にする | テスト仕様承認が必要 |
| C-006 | Private Endpoint Health CheckのHealth Check Sourceは通常3 AZを要求し、原則2 AZと衝突する | 低コストラボはRTO合否対象外。HA検証時だけCommon VPCを3 AZへ拡張し、Health Check ID/SG/TTLを検証 | Phase 6実証が必要 |

## 7. 追加要件ID

| ID | 要件 | 判定条件 |
|---|---|---|
| MG-001 | 計画停止時間0分の移行・切り戻し | DNS切替、既存接続、認証、ミラー停止期間、復旧を記録 |
| CT-001 | Service Aのコード固定後の変更禁止 | freeze hashとCI差分検知が一致 |
| QA-001 | HTTPだけでなくUAT業務結果を検証 | CRUD、DB、transaction、冪等性、順序、side effectなしを確認 |
