# 基本設計

## 0. 今回のAWS検証プロファイル

検証環境はsingle-AZ・single-task構成とする。Application Load Balancerのsubnetだけは異なる2 AZを必要とするため2 AZへ配置し、Service A/Prod/UATの各ECS serviceは同一の選択AZに1 taskずつ置く。ALBのcross-zone load balancingで片方のAZにだけあるtargetへ転送できるが、AWS推奨の各enabled AZにhealthy targetを置く状態ではなく、選択AZの障害時は全体停止する。

- 各VPCにAZ-a/AZ-bのサブネットを用意する。
- 各Internal ALBを2AZへ配置する。
- Service A、Prod、UATの各ECS serviceは選択AZに1 task（合計3 task）とする。
- RDSは2AZのDB subnet groupを使用するが、DBインスタンスはSingle-AZとする。
- Interface Endpointは1AZ配置とし、AZ障害時のAWS API到達性は保証しない。
- RDS Multi-AZ、Endpointの2AZ冗長化、Private CA、NAT Gatewayは今回の検証プロファイルに含めない。

この構成はsingle-AZの検証用最小構成であり、ALB以外の処理層は1 AZ、ECSは各service 1 taskのため、可用性要件AV-001を満たす本番構成ではない。TC-002ではhealth-check control pathを保ったRelay Lambda/API統合のservice-level failureに限りRTOを記録し、復旧判定には認証済みの保護されたuser GETを使う。5分の安定hold-downはRelay復帰後の自動failbackにだけ適用し、Secondaryへ切り替えるRTOには含めない。AZ全停止を含むHA達成判定は独立したHA profileで行い、この構成の測定結果には`profile=lab-constrained`と障害範囲を付ける。

## 1. 推奨構成

Service AのNext.js画面はServer Component/API routeからだけ本番APIを呼び出す。ブラウザから`api.example.internal`へ直接接続させず、Bearer Token、Private CA、Private DNSの情報をclient bundleへ渡さない。画面からの操作はService Aのserver-only処理が既存の本番API契約を使って送信し、DNS切替時も同じ設定値を解決する。

### 1.1 データプレーン

1. サービスAは `https://api.example.internal` に通常のHTTP APIを送る。
2. Private Hosted ZoneのPrimary AliasはAPI Gateway用Interface VPC Endpointへ解決する。
3. API Gatewayはbodyを含まないREQUEST authorizer入力でLambda⑥を呼ぶ。Lambda⑥はbody-bearing methodのContent-Length、7,000-character path/query、7,500-byte combined header valuesをintegration前に検証する。bodyless GET/DELETEではContent-Length欠落または0を許可し、bodyは許可しない。
4. Private REST API Gatewayは許可されたrequestだけをLambda①へLambda proxy integrationで渡す。
5. Lambda①はBearer認証を確認し、本番Internal ALBへ同期転送する。本番応答だけをサービスAへ返す。
6. 本番応答の認証結果を確認する。Prodが401/403の場合はSQSへ登録せず、本番応答だけを返す。
7. 認証済みリクエストについて、AppConfigのroute policyを確認し、変更系routeの必須Idempotency-Key、サイズ上限、許可されたデータだけを検証・マスクしてSQS FIFOへ送る。SQS登録の失敗は本番応答を失敗扱いにしない。
8. Lambda②はSQSを受信し、UAT専用Bearer Tokenを付与してUAT Internal ALBへ送る。UATのHTTP結果はサービスAへ返さない。
9. UAT側サービスBはIdempotency KeyをDBトランザクション内で処理する。

### 1.2 フェイルオーバー

同じ `api.example.internal` のSecondary Aliasは本番Internal ALBを指す。中継Primaryが不健全かつProd Secondaryが健康な場合、DNSは本番ALBへ解決され、サービスAのコード変更なしに既存のAPI契約と本番Bearer Tokenで直接接続できる。Service Bはプロキシ経由・直接ALB経由の両方でBearer認証を必須とし、直接経路が認証gateを迂回しないようにする。本番自体が停止している場合はSecondaryも不健全となり、切替だけでは復旧しない。Lambda③/Common VPC/metric経路が停止すると両metricが欠測するため自動でSecondaryを選べる保証はなく、Critical alarmとhealth path復旧Runbookを使う。AZ全停止に対する自動切替はこのsingle-AZ compute profileの保証外である。Lambda③がPrimary障害を検知するとDynamoDBの`failoverGapGate`をOPENにし、Relay復帰後のLambda①はProd同期を継続してSQS enqueueだけを抑止し、Lambda②はUAT I/Oを止めて自身のMain ESMを無効化する。Lambda①/②は`lastProbeAt`が150秒より古い場合もcontrol state不明と判断して同じfail-closed動作を行う。Route 53の自動failbackだけではgateを解除しない。最後の成功probe以降のProd変更について直接/Relayの`ingressPath`、Correlation ID、sequence、SQS、UAT結果を照合する。未転送変更がある、または転送有無を確定できない場合はUAT状態を不整合の可能性ありとして扱い、欠番sequenceを自動skip/replayせず、operatorが別途承認済みUAT修復を行うまでmirrorを停止する。照合上未転送変更がない場合だけ監査付きでgateを閉じられる。自動再同期機能は本対象外であり、修復不能時はUAT mirror停止を継続する。

## 2. コンポーネント責務

| コンポーネント | 責務 | 失敗時の扱い |
|---|---|---|
| Service A | 画面/APIクライアント。通常の本番API契約のみを知る | 中継の存在・UATを知らない |
| Private API Gateway | private ingress、method/path、resource policy、payload制限 | 5xx/timeoutは中継障害として監視 |
| Lambda⑥ Payload Guard | REQUEST authorizerとしてbodyなしでContent-Length、path/query、header valueの長さを検証し、許容sizeだけintegrationへ進める。Common VPC isolated subnetからCloudWatch Logs VPCEだけへ通信 | body-bearing requestのContent-Length欠落/重複/不正/超過、bodyless operationへのbody、path/query/header予算超過はProd到達前に拒否。header値をログに出さない。AWSのContent-Length/Chunked/header表現とegress制限はPhase 1 PoC/CDK Assertions gate |
| Lambda① | auth gate、prod同期転送、mask、AppConfig判定、failover gap gate/freshness読取、SQS送信、構造化ログ | 本番応答を優先。mask/SQS/route-control/failover gap gateの失敗または150秒超のstale stateはUATだけ抑止 |
| SQS FIFO | UATバッファ、MessageGroup単位の順序、DLQ | UAT障害時も本番から隔離 |
| Lambda② | UAT認証付与、論理リクエスト単位の永続HTTP試行枠予約（最大4回）、HTTP分類/再試行、failover gate/freshness確認とMain ESM停止、failure queue、メトリクス | 4枠消費後はSQS再配信でもUAT HTTPを行わず隔離保存だけを再試行。gate OPENまたは150秒超のstale stateではUAT I/Oなし・Main ESM停止。重複はDBで吸収 |
| Lambda④ | 承認済みfailure recordだけを、最新AppConfigとROUTE53/GLOBAL gateを検証して同期replayし、UAT結果を台帳へ記録 | Lambda②/⑤と実行Roleを分離し、SQS受信/送信/削除やESM操作を許可しない。gate/settings不明・staleならreplayを拒否 |
| Lambda③ | Primary/Secondary個別TLS probe、DynamoDB route-controlによる5分復帰hold-down、health metric発行 | probe/control-path/route-control障害時はPrimaryをUnhealthyに保つ。health-checker全体停止時にSecondary選択は保証できない。業務SQS/ESM操作や業務Secretを持たない |
| Lambda⑤ | DLQ guard、stale lease sweep、main ESM停止、failure recordの永続化 | 共有DynamoDB lockで直列化し、DLQ itemのACK前にsourceAckReadyを確認。UAT/Prod APIへ直接接続しない |
| Health-check failure queue | Scheduler delivery、Lambda③ probe、Lambda⑤ scheduled sweepの失敗eventを受けるStandard queue | 1件以上でCritical通知。自動DNS切替の代わりとは扱わない |
| EventBridge Scheduler | 1分ごとにLambda③ probeとLambda⑤ stale lease sweepを起動。payloadへ`<aws.scheduler.scheduled-time>`を渡し、FlexibleTimeWindow OFF、delivery retryなし、event age 60秒 | Lambda async ageとの合算でscheduled eventのstale cutoffは150秒。failure queueとheartbeat alarmで起動/実行失敗を可視化 |
| MirrorCircuitState | route単位のSQS enqueue circuit breaker、Global PII emergency latch、Route 53 Primary復帰hold-down、failover gap gateをDynamoDBで管理 | Lambda①のstate read障害はSQS登録をfail-closedにしてProd応答を継続。Lambda③のroute-control障害はPrimary healthをUnhealthyに保ちCritical通知。gap gateはoperatorだけが解除 |
| MirrorFailureRecords | SQS送信失敗・DLQ guard時のマスキング済み再送envelope、HMAC requestId由来failureRecordId、failureDeliveryStateを14日保持。metadata 8 KiB以下、DynamoDB item 350 KiB以下 | raw PIIは保存せず、`sourceAckReady`とESM Disabledを確認してからsource/DLQを終端ACK |
| Service B | 本番/UAT共通CRUD、認証、業務処理 | UAT障害はSQSへ滞留/隔離 |
| RDS | 環境別に業務データとidempotencyを保持 | 共有禁止、公開禁止 |
| AppConfig | routeごとのmirroring policyと運用flag | 取得/検証失敗はUAT転送停止 |
| MirrorGroupBlocks | Lambda②が同一Groupのfailure後にblocked状態を保持するDynamoDBテーブル | blocked中はUATへ送らずfailure queueへ保全。operator再送完了後だけ解除 |

## 3. 正常系シーケンス

```mermaid
sequenceDiagram
    participant A as Service A
    participant DNS as Private Hosted Zone
    participant APIGW as Private API Gateway
    participant G as Lambda⑥ Payload Guard
    participant R as Lambda①
    participant P as Prod ALB/ECS
    participant Q as SQS FIFO
    participant F as Lambda②
    participant U as UAT ALB/ECS

    A->>DNS: api.example.internal
    DNS-->>A: Primary -> API Gateway VPCE
    A->>APIGW: HTTP API + Prod Bearer + Idempotency-Key
    APIGW->>G: REQUEST authorizer (headers only)
    alt body length <= 2 MiB and unambiguous
        G-->>APIGW: allow (cache disabled)
    else missing/invalid/>2 MiB
        G-->>APIGW: reject before Lambda① (413 mapping)
    end
    APIGW->>R: Lambda proxy event (allowed request only)
    R->>R: auth gate / correlation ID
    par Prod同期処理
        R->>P: same method/path/query/body + Prod auth
        P-->>R: production response
    and ミラー準備（結果を待ち合わせる）
        R->>R: AppConfig route判定 + allowlist mask/HMAC
    end
    alt Prod 401/403またはProd失敗
        R->>R: ミラー準備結果を破棄し理由を記録
    else Prod 2xx + 有効なETag
        R->>R: sequence / Group / Idempotencyを照合
        R->>Q: masked messageをhard deadline内に送信
    end
    R-->>APIGW: production response only
    APIGW-->>A: production response only
    Q->>F: FIFO event
    F->>F: UAT config/Idempotency-Key
    F->>U: masked request + UAT auth
    U-->>F: status/result
```

Lambda①は認証後にProd同期HTTP、AppConfigの検証済みcache参照、mask準備を並行する。mirror準備は100ms deadlineを超えたらその要求のUAT連携を諦め、開始済みSDK requestをabortしてsettleまで待つ。Prodが2xxと有効ETagを返した場合だけ、Global PII emergency latchをキャッシュなし強整合Getで読み、sequenceを確定してSQSへ送る。gate read、状態更新、SendMessage、ENQUEUED確定を250ms absolute deadlineに含める。各AWS SDK clientは`maxAttempts=1`、network timeout/AbortSignalを設定し、処理結果を確定してから応答する。Prod 401/403/その他の失敗時はmirror準備結果を破棄しSQSへ送らない。未完了Promiseをhandler終了後へ残さない。SQS送信結果が不明、gate読取失敗、deadline超過ではUAT登録をfail-closedにして本番レスポンスを継続し、`SEND_PENDING`をconsumerがUATへ送らない。PII leakage pre-send verifierがraw保護値の残存を検出した場合はpayloadを送らず、`PiiLeakDetected`のみをEMFへ出し、Global latchをOpenにする。SQS送信が5回/60秒連続で失敗した場合はDynamoDBの`MirrorCircuitState`（PK=`route#<METHOD>#<routeTemplate>`。許可値は`route#POST#/users`、`route#PUT#/users/:id`、`route#DELETE#/users/:id`。Global行はPK=`GLOBAL`/SK=`CONTROL`）を条件付き更新して共有circuit breakerを30秒Openにする。状態ストアGet/Update失敗もSQSを停止しProd応答を継続する。cooldown後のHalf-Openは1実行だけを条件付き許可し、3回連続成功でClosed、失敗で再Openする。Global emergency latchはAppConfig cacheと別の強制拒否であり、operatorは二次措置としてmain queue policyのLambda① SendMessageをDenyし、UAT ALB ingressを拒否する。Prod成功後のSQS欠損はOutbox対象外のためbest-effortとし、Correlation ID単位で差分を可視化する。

### 同期処理のtimeout budget

Lambda①はAPI Gateway統合8秒に対して7秒で強制終了し、Prod同期HTTP timeoutは5秒とする。AppConfig検証済みcache/masking準備は100ms deadline、Prod成功後のfresh Global latch readからSQS ENQUEUED確定は250ms absolute deadline内に行う。合計deadlineとAPI Gateway応答余裕は性能試験で確認し、timeout/cancel後のHTTP/SQS/DynamoDB処理がhandler終了後に残らないことを要求する。Lambda①/②は各実行環境のmodule cacheにAppConfig Data Plane configuration tokenと検証済み設定を保持し、通常poll間隔30秒、最大staleness 60秒とする。cold startまたはsession失効時に`StartConfigurationSession`を1回だけ呼び、以後は`NextPollConfigurationToken`を使って`GetLatestConfiguration`を呼び、応答のtokenと`NextPollIntervalInSeconds`を保存する。next pollはAWS指定間隔を短縮しない。cacheが60秒を超える場合はAppConfigValid=falseとしてfail-closedする。TTL更新はsingle-flight lockで直列化し、token期限切れ時はnew sessionを確立する。取得/schema/version/期限検証失敗時はfail-closedでlast-known-goodを使わない。緊急PII latchはAppConfig cacheを経由せず、対象requestごとにDynamoDB強整合readを行う。

Lambda②のsequence recordは`httpAttemptSlotsConsumed`を0〜4で永続保持する。各外向きUAT HTTP要求の直前に、processing leaseとfencing tokenが有効でcounterが4未満であることを条件に1枠を原子的に予約し、条件付き更新の結果が不明ならHTTPを送らない。Lambda実行の再配信やfailure record保存失敗後もcounterを戻さず、4枠消費後はUAT HTTPを呼ばず隔離記録の保存だけを再試行する。これにより、同一sequenceに対する通常処理の累積HTTP送信回数は最大4回となる。手動再送は別の承認済みreplay予算として記録し、通常試行上限を暗黙にリセットしない。

## 4. 障害系シーケンス

```mermaid
sequenceDiagram
    participant A as Service A
    participant DNS as Route 53 Failover
    participant H as Lambda③ / route-control
    participant R as Lambda①
    participant P as Prod B
    participant Q as SQS FIFO
    participant F as Lambda②
    participant U as UAT B

    H->>H: Primary probe failure
    H->>H: Persist failoverGapGate=OPEN and lastProbeAt
    H->>DNS: Publish Primary unhealthy metric
    A->>DNS: resolve api.example.internal
    alt Primary selected
        DNS-->>A: Relay API Gateway VPCE
        A->>R: request (same contract)
        R->>P: Continue synchronous Prod request
        P-->>R: Prod response
        R->>R: OPEN/stale route-control state suppresses SQS enqueue
        R-->>A: Prod response only
    else Secondary selected
        DNS-->>A: Prod ALB
        A->>P: direct Prod request (same contract)
        P-->>A: Prod response
    end
    Q-->>F: On next batch, read gate/freshness before UAT I/O
    F->>F: OPEN/stale state disables own ESM; do not ACK
    Note over Q,U: Existing messages remain buffered; in-flight HTTP cannot be cancelled atomically
    H->>DNS: After stable recovery, publish Primary healthy metric
    DNS-->>A: Automatic failback may return to Relay
    Note over H,U: Gate stays OPEN. Reconcile all Prod mutations since last fresh probe by ingressPath/Correlation ID/sequence/SQS/UAT outcome; no sequence skip or automatic replay
    alt No unmatched Prod mutation, or separately approved UAT repair completed
        H->>H: Operator closes gate with two-person audit
        F->>Q: Enable ESM after queue/sequence checks
        Q->>F: Resume FIFO delivery
        F->>U: Send ordered masked request
    else Missing/uncertain mutation
        Note over Q,U: Keep gate OPEN and UAT mirroring paused; preserve queues
    end
```

## 5. 運用停止状態

| 状況 | AppConfig enqueue | Event Source Mapping | UAT forwarder |
|---|---:|---:|---:|
| 通常 | ON | Enabled | ON |
| UATメンテナンス（buffer-only） | ON | Disabled | OFF |
| UAT過負荷（buffer-only） | ON | Disabled | OFF |
| マスキング不具合 | OFF | Disabled | OFF |
| PII漏えい疑い | OFF | Disabled | OFF |
| 本番性能劣化 | OFF | 状況に応じる | 状況に応じる |

`mirroringEnabled`はroute全体、`sqsEnqueueEnabled`は新規SQS登録、`uatForwardingEnabled`はLambda②の転送を制御する。実効enqueueは`mirroringEnabled && sqsEnqueueEnabled && AppConfigValid && route.enabled`、実効forwardは`AppConfigValid && uatForwardingEnabled && ESM.enabled`とする。UATメンテナンス/過負荷はbuffer-only（enqueue ON、forward OFF）を標準とし、queue ageが14日の保持期限へ近づく場合は停止継続の承認を取り直す。PII疑い・mask不具合・本番性能劣化はenqueue/forwardを両方OFFにする。3つのflagが矛盾した場合はOFFを有効とする。停止は必ず先にEvent Source MappingをDisabledにし、Disabled確認・in-flight処理の完了/保全を確認してから`uatForwardingEnabled=false`を反映する。この順序により、buffer-only中にLambda②が成功ACKしてメッセージを削除する窓を作らない。AppConfig invalidをLambda②が検知した場合はUATへ送信せずACKせずに保全し、DLQ/再開手順へ送る。再開はmask policy、Secret、queue age、DLQを確認後、flagを順に有効化し、最後にMappingを有効化する。

## 6. AWS構成図

```mermaid
flowchart LR
    subgraph C[Common VPC 10.0.0.0/16]
      A[Service A ECS]
      ALBA[Internal ALB A]
      VPCE[execute-api Interface VPCE]
      R[Lambda① Relay]
      F[Lambda② Forwarder]
      MREPLAY[Lambda④ Manual Replayer]
      H[Lambda③ Health probe]
      G[Lambda⑤ DLQ guard / lease watchdog]
      EP[AWS service endpoints]
    end
    subgraph M[AWS managed services]
      APIGW[Private REST API Gateway]
      Q[(SQS FIFO)]
      APP[AppConfig / Secrets Manager / CloudWatch / Scheduler]
    end
    subgraph P[Prod VPC 10.1.0.0/16]
      ALBP[Internal ALB Prod]
      BP[Service B ECS Prod]
      DBP[(RDS Prod)]
    end
    subgraph U[UAT VPC 10.2.0.0/16]
      ALBU[Internal ALB UAT]
      BU[Service B ECS UAT]
      DBU[(RDS UAT)]
    end
    DNS[Route 53 Private Hosted Zone<br/>api.example.internal Primary/Secondary]
    RP[relay-primary.example.internal<br/>Primary health alias]
    PD[prod-direct.example.internal<br/>diagnostic alias]
    UD[uat-direct.example.internal<br/>UAT relay-only alias]
    HC[Route 53 CloudWatch Metric Health Checks<br/>standard resolution / 1-of-1]
    SCH[EventBridge Scheduler]
    HFQ[(Health-check failure queue<br/>Standard SQS)]
    SNS[SNS alerts]
    DLQ[(SQS DLQ)]
    FQ[(SQS failure queue)]
    OP[DLQ operator]
    GB[(MirrorGroupBlocks)]
    MC[(MirrorCircuitState)]
    MF[(MirrorFailureRecords)]
    Client[利用者] --> ALBA --> A
    A --> DNS
    DNS --> VPCE --> APIGW --> R
    RP --> VPCE
    DNS -.->|Secondary failover| ALBP
    PD --> ALBP
    UD --> ALBU
    R -->|VPC Peering| ALBP --> BP --> DBP
    R --> Q --> F
    F -->|VPC Peering| ALBU --> BU --> DBU
    MREPLAY -->|VPC Peering: UAT only| ALBU
    R --> EP
    F --> EP
    G --> EP
    H -->|diagnostic probes| VPCE
    H -->|direct prod probe| ALBP
    HC -->|RelayPrimaryProbe + ProdDirectProbe| DNS
    APP -.-> R
    APP -.-> F
    APP -.-> MREPLAY
    Q -.-> DLQ
    DLQ -->|failed item event / group block| G
    F -.-> FQ
    F -.-> GB
    FQ -->|masked failure reference| OP
    OP -->|failureRecordId + attemptId| MREPLAY
    MREPLAY -.-> GB
    MREPLAY -.-> MF
    R -.-> MF
    F -.-> MF
    G -.-> GB
    G -.-> MF
    R -.-> MC
    SCH --> H
    SCH --> G
    SCH -.-> HFQ
    H -.-> HFQ
    G -.-> HFQ
    CW[CloudWatch Alarms] --> SNS
```

## 7. ネットワーク構成図

```mermaid
flowchart TB
  C1[Common private route table<br/>10.1.0.0/16 -> pcx-prod<br/>10.2.0.0/16 -> pcx-uat]
  P1[Prod route table<br/>10.0.0.0/16 -> pcx-prod]
  U1[UAT route table<br/>10.0.0.0/16 -> pcx-uat]
  C1 --- P1
  C1 --- U1
  P1 -.-x U1
  L1[Lambda① SG] --> P1
  L2[Lambda② SG] --> U1
  L4[Lambda④ SG] --> U1
  L5[Lambda⑤ SG] --> C1
  SA[Service A SG] --> C1
  DB1[RDS Prod SG] -->|only Prod ECS SG:5432| P1
  DB2[RDS UAT SG] -->|only UAT ECS SG:5432| U1
```

## 8. CI/CD構成図

```mermaid
flowchart LR
  PR[GitHub Pull Request] --> CI[Actions quality gates]
  CI --> TEST[lint/type/unit/integration/contract/CDK synth]
  TEST --> ECR[ECR immutable SHA image]
  ECR --> UAT[UAT Environment approval/deploy]
  UAT --> SMOKE[Health + contract + E2E smoke]
  SMOKE --> CANARY[Prod approval<br/>Lambda Alias 10% / ECS rolling]
  CANARY --> OBS[5 min CloudWatch observation]
  OBS -->|pass| FULL[Alias 100% / ECS stable]
  OBS -->|fail| RB[Alias old version / ECS circuit breaker rollback]
```

GitHub ActionsのAWS認証はOIDCで行い、long-lived access keyは使わない。CodeDeployは使用しない。
