# 要件整理・制約

## 1. 対象

サービスAがサービスB本番へ送るHTTP APIを、中継基盤で受信する。中継基盤は本番へ同期転送し、その本番レスポンスだけをサービスAへ返す。認証済みでミラーリング対象のリクエストだけを、個人情報を決定的に変換してSQS FIFOへ登録し、Lambda②がUATへ非同期転送する。

## 2. 機能要件

| ID | 要件 | Phase | 判定条件 |
|---|---|---|---|
| FR-001 | サービスAはNext.js画面からユーザーCRUDを実行する | 1 | 直接接続で登録・一覧・取得・更新・削除が成功 |
| FR-002 | サービスBは本番/UATで同一コードベース・同一不変イメージを使う | 1/7 | 同一image digestを両環境へ昇格し、環境設定・認証情報は分離 |
| FR-003 | Private REST API Gatewayで汎用プロキシを提供する | 3 | HTTP method/path/query/許可ヘッダー/bodyを契約どおり転送 |
| FR-004 | Lambda①は本番APIへ同期転送する | 3 | 本番レスポンスをサービスAへ返し、UAT応答を混入しない |
| FR-005 | AppConfigでroute単位のミラーリングを制御する | 5 | 未登録/無効/取得・schema・version・期限検証失敗はUAT転送なし。AppConfig Data PlaneはIAM/TLSで認証し、last-known-goodは実行に使わない |
| FR-006 | SQS FIFOでUAT転送を非同期化する | 4 | 同一MessageGroup内の順序、異なるGroupの並列性、masked envelope 332 KiB上限、failure metadata 8 KiB上限、failure queue body+全属性340 KiB上限、failure record item 350 KiB上限を確認 |
| FR-007 | Lambda②はUATへ転送し、失敗を分類する | 4 | 408/425/429/500/502/503/504/ネットワークtimeoutは同じIdempotency-Key/bodyで論理sequenceあたり累積最大4回試行する。送信前にDynamoDBへ試行枠を条件付き予約し、SQS再配信後も上限を引き継ぐ。各invoke開始後27秒のdeadlineで、残り8秒未満は新HTTPを開始しない。枯渇後は隔離記録だけを再試行する。501/505を含むその他の4xx/5xxは再試行せず隔離 |
| FR-008 | DLQ/failure queueから手動再送できる | 4/5 | 永続counterでfailure recordあたり最大3 replay、Group reopen round最大3回とし、ESM Disabled・Lambda② executions=0・in-flight=0・対象UAT version一致を確認後に再送する。権限・監査・冪等性を確認 |
| FR-009 | Lambda③がPrimary/Secondaryを個別監視する | 6 | 中継障害と本番障害を区別できる |
| FR-010 | Route 53 Private Hosted ZoneでFailoverする | 6 | 同一DNS名のPrimary/Secondaryを切替え、RTOを実測 |
| FR-011 | 構造化ログ・CloudWatch/SNS/Dashboardを提供する | 5 | Correlation IDで処理経路を追跡 |
| FR-012 | Fault Injectionをハンズオン専用にする | 8 | 本番とは別の検証AWSアカウントのみで実行し、本番ARNへの操作はSCP/IAMで拒否。非認証・期限切れ起動不可 |
| FR-013 | プロキシとミラー対象payloadのサイズを制限する | 3/4 | raw JSON request/response bodyは各2,097,152 bytes以下。request path+queryは7,000 characters以下、request header values合計は7,500 UTF-8 bytes以下。AWS Private APIのhard quotaはcombined header values 8,000 bytes、absolute URL 8,192 characters。reserved authority/stage/mapping overhead 1,192 charactersを含めてもURL上限を超えない。Lambda⑥ REQUEST authorizerのContent-Length limitは2,097,152 bytesで、body-bearing operationだけを検証し、bodyless GET/DELETEの欠落/0 lengthを許可する。Lambda⑥ app上限超過はLambda① invocation/Prod HTTP前に413。AWSのmethod ARN 1,600 bytes超過は414。Lambda①に到達した合成request eventの5 MiB超過はProd HTTP前413とし、Content-Length/Chunked/header/url PoC不成立・不明時はDNS切替を禁止。Prod response超過はbodyなしsanitized 502+alarm。serialized Lambda request/response envelopeは各5 MiB以下。masked envelopeは332 KiB以下、failure metadataは8 KiB以下、failure queue body+全属性は340 KiB以下、DynamoDB failure itemは350 KiB以下。超過時はUATへ送らずProd応答を優先 |

## 3. 非機能要件

| ID | 要件 | 設計上の扱い |
|---|---|---|
| AV-001 | 中継障害RTO目標1分、最大5分 | single-compute-AZ labではCloudWatch metric health checkをRoute 53 Failover recordに結び、Lambda③のTLS検証付きPrimary/Secondary probeでRelay integration failureを自動切替する。Lambda③はroute-control OPEN、Global UAT pause、またはMain ESM Disabledのいずれかを確認してからUnhealthy signalを発行する。状態制御が失敗してもProd優先でfailoverを継続し、Critical FailoverControlUncertainを通知する複合障害境界を明記する。RTO終点はSecondary経由の最初の認証付き非破壊HTTP 200とし、連続3回200は別の安定確認値とする。Primaryへの自動failbackは連続5分成功probe後だけ許可する。DNS failback後もgate/latchは自動解除しない。照合証跡が揃うまでmirror再開を禁止する。health-checker/Common VPC/VPCE障害時は自動切替を保証しない。RTOは実測し、1分達成は保証しない |
| AV-002 | 欠損原因をCorrelation ID単位で識別 | Service B ProdはIdempotency-Key、Correlation ID、ingressPath、結果versionを業務更新と同一DB transactionで記録し、これをfailover期間のmutation完全性照合元とする。payloadやPIIを含まない。照合対象は最後のfresh probe以降の全mutationとし、Prod台帳をSQS sequence/sendおよびUAT outcomeへCorrelation ID単位で突合する。CloudWatch logsは補助証跡で完全性の正本にしない。Prod台帳はgate OPEN中は削除せず、close後90日保持する。これはTransactional Outboxや自動再送ではない。証跡欠落、未転送または結果不明があればUAT mirror停止を継続する |
| AV-003 | UAT障害を本番へ波及させない | SQS、Lambda②Reserved/MaximumConcurrency、短い同期待ち時間 |
| AV-004 | UAT重複を業務効果1回にする | 変更系ミラー対象はIdempotency-Key必須。UAT DBのUNIQUE制約と同一トランザクション。FIFOだけに依存しない |
| AV-005 | transientのみ最大3 retry | 408/425/429/500/502/503/504/timeoutをtransientとし、同じIdempotency-Key/bodyによる論理sequence全体のHTTP試行を初回含む最大4回。`httpAttemptSlotsConsumed`を各HTTP要求の直前に永続・条件付き予約し、Lambda終了・SQS再配信・隔離記録保存失敗をまたいでも累積上限を超えない。各invoke開始後27秒のdeadlineで残り8秒未満なら新HTTPを開始しない。HTTP結果不明も上限内で再試行し、枯渇後はUAT HTTPをせず隔離保存だけを再試行する。Main queueのunexpected handler errorは`maxReceiveCount=5`（初回を含む5配信後DLQ）で保護する。SQS receive countとHTTP試行回数を分離記録 |
| PF-001 | 本番p95増加目標300ms以内 | ベースラインをPhase 1で計測し、同期Prod HTTP転送時間とSQS enqueue待ち時間を別々に記録し、ユーザー応答への各寄与と合計を比較 |
| PF-002 | UAT連携p95 5秒以内 | Lambda①受信時刻からUAT受信/完了までをCorrelation IDで測定 |
| PF-003 | 同一リソース順序維持 | `MessageGroupId=resourceKey`とProd成功ETagの単調増加versionを使う。UATは署名済みsequence/versionをDB transactionで検証する。Service Aはミラー専用sequenceを送らない。順序契約のないrouteは対象外とする |
| PF-004 | UAT負荷制御 | FIFO、BatchSize、MaximumConcurrency、ReservedConcurrency、滞留アラーム |
| SE-001 | PIIをSQSへ生で入れない | allowlist policy、HMAC-SHA256、Authorization除去、失敗時fail-closed |
| SE-002 | 本番/UAT認証情報分離 | Lambda①は本番認証/HMAC、Lambda②はUAT認証だけ取得 |
| SE-003 | 機密情報をログに出さない | body/token/password/HMAC key/PII URLを禁止 |
| SE-004 | DNS queryを許可リスト化しDNS exfiltrationを抑止 | 3 VPCへstandard Route 53 Resolver DNS Firewall、VPC別allowlist、default block、blocked-query monitoring。SG/route/Endpoint policyも併用 |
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
- 変更系routeではService AのUUID v4 `Idempotency-Key`を要求する。RelayとProd Service BはUUID v4を検証し、RelayはUAT向けにHMAC化したopaque keyを送る。UAT Service Bは有効な内部leaseがある場合だけopaque keyを受け付ける。
- Fault Injectionは本番とは別の専用検証アカウント、対象ARN allowlist、SCP/IAM Deny、承認、期限、CloudTrail監査を必須とする。

## 5. 今回の検証プロファイル（本番想定との差分）

月額3,000円の制約を踏まえ、AWS上のハンズオンは常時稼働の高可用性構成ではなく、次の低コストプロファイルを候補とする。Application Load Balancerは異なる2つのAZのサブネットを要求するためALBのみ2 AZとし、ECS task、RDS、Interface Endpointは1 AZへ集約する。これはsingle-AZ運用であり、HAを意味しない。

- 各VPCはAZ-a/AZ-bのサブネットを作成する。
- Internal ALBは2AZで構成する。
- Service A、Service B本番、Service B UATは各1タスクを同じ選択AZへ配置する（計3 task）。ALBのcross-zone routingで転送できるが、各enabled AZにtargetを置くAWS推奨状態ではない。
- RDSはDB subnet groupを2AZとするが、DBインスタンスはSingle-AZとする。
- Interface VPC Endpointは原則1AZだけに配置し、Endpoint障害時の可用性を検証対象外とする。
- NAT Gateway、RDS Multi-AZ、Private CAは採用しない。ローリング更新中の一時的な追加taskを除き、通常は各service 1 taskとする。

このプロファイルは「ALBの作成要件を満たすsingle-task構成」であり、選択AZの障害時にサービス全体が停止する。実運用想定では、ECSタスク、Interface Endpoint、RDSを2AZ以上へ冗長化する。

## 6. 要件の矛盾・実装前に承認が必要な事項

| ID | 内容 | 推奨案 | 承認/実測 |
|---|---|---|---|
| C-001 | 1分SchedulerとRTO1分は保証として両立しない | Route 53のCloudWatch metric health checkを両recordへ設定し、Lambda③の1分TLS probeでmetricを更新する。RTO 1分は目標のまま、実測とDNS/client cacheの範囲で評価 | Phase 6でAWS上の実測が必要 |
| C-002 | `example.internal`に公開ACM証明書は発行できない | ラボCA証明書をACMへインポートし、サービスAにCAを配布。実運用は既存PKI/AWS Private CAを別見積 | 証明書運用方針の承認が必要 |
| C-003 | 月額3,000円と3VPC/ALB/RDS/Endpoint常時稼働は不成立 | Phase 1はDocker、AWSは時間課金の短時間検証。今回のAWSはALB制約対応の低コストプロファイル、常時HAは別予算 | 予算または構成プロファイルの承認が必要 |
| C-004 | サーバー生成IDをPOST後にマスクするには応答依存になる | ハンズオンのPOSTはクライアント生成UUID v4 `id`と`Idempotency-Key`を必須にする。既存APIで不可なら専用IDマッピング設計を追加 | Phase 1契約確認が必要 |
| C-005 | 30秒遅延はAPI Gateway同期制約に近い | 同期経路の障害注入は8/15/25秒、30秒はUAT非同期の試験にする | テスト仕様承認が必要 |
| C-006 | Private Endpoint Health Check Sourceは3 AZを要求し、calculated health checkでCloudWatch metric checkと併用できない | 2AZ labではCloudWatch metric health checkだけを採用し、Lambda③がPrimary/SecondaryのTLS/healthをprobeする。Private Endpoint Health Checkを使う別案は3AZ Sourceを含め別途設計・費用承認する | AWS公式制約確認済み。RTO実測はPhase 6 |

## 7. 追加要件ID

| ID | 要件 | 判定条件 |
|---|---|---|
| MG-001 | 計画停止時間0分の移行・切り戻し | DNS切替、認証成功結果、既存接続、mirror停止/再開時刻・停止継続時間、復旧を記録 |
| CT-001 | Service Aのコード固定後の変更禁止 | freeze hashとCI差分検知が一致 |
| QA-001 | HTTPだけでなくUAT業務結果を検証 | CRUD、DB transactionはTC-023、同一resource順序はTC-007、冪等性はTC-008、side effectなしはTC-023で個別検証する。API契約はTC-025で確認 |
