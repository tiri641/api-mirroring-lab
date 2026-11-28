# 基本設計

## 0. 今回のAWS検証プロファイル

完全なシングルAZは採用しない。Application Load Balancerは異なる2つのAZのサブネットを必要とするためである。今回は、ALBの空AZによる障害・503リスクを避けるため、各AZへ最小1タスクを置く「ALB制約対応の低コスト構成」とする。

- 各VPCにAZ-a/AZ-bのサブネットを用意する。
- 各Internal ALBを2AZへ配置する。
- 各ECSサービスは1タスク/AZ（合計2タスク）とする。
- RDSは2AZのDB subnet groupを使用するが、DBインスタンスはSingle-AZとする。
- Interface Endpointは1AZ配置とし、AZ障害時のAWS API到達性は保証しない。
- RDS Multi-AZ、Endpointの2AZ冗長化、Private CA、NAT Gatewayは今回の検証プロファイルに含めない。

この構成はALBの作成・疎通確認を可能にする最小構成であり、RDSとInterface Endpointが冗長化されていないため、可用性要件AV-001を満たす本番構成ではない。RTOの合否はHA検証プロファイルでのみ判定し、この構成の実測値には`profile=lab-constrained`を付ける。

## 1. 推奨構成

Service AのNext.js画面はServer Component/API routeからだけ本番APIを呼び出す。ブラウザから`api.example.internal`へ直接接続させず、Bearer Token、Private CA、Private DNSの情報をclient bundleへ渡さない。画面からの操作はService Aのserver-only処理が既存の本番API契約を使って送信し、DNS切替時も同じ設定値を解決する。

### 1.1 データプレーン

1. サービスAは `https://api.example.internal` に通常のHTTP APIを送る。
2. Private Hosted ZoneのPrimary AliasはAPI Gateway用Interface VPC Endpointへ解決する。
3. Private REST API GatewayはLambda①をLambda proxy integrationで呼ぶ。
4. Lambda①は認証を確認し、本番Internal ALBへ同期転送する。本番応答だけをサービスAへ返す。
5. 本番応答の認証結果を確認する。Prodが401/403の場合はSQSへ登録せず、本番応答だけを返す。
6. 認証済みリクエストについて、AppConfigのroute policyを確認し、変更系routeの必須Idempotency-Key、サイズ上限、許可されたデータだけを検証・マスクしてSQS FIFOへ送る。SQS登録の失敗は本番応答を失敗扱いにしない。
7. Lambda②はSQSを受信し、UAT専用Bearer Tokenを付与してUAT Internal ALBへ送る。UATのHTTP結果はサービスAへ返さない。
8. UAT側サービスBはIdempotency KeyをDBトランザクション内で処理する。

### 1.2 フェイルオーバー

同じ `api.example.internal` のSecondary Aliasは本番Internal ALBを指す。中継基盤だけが不健全と判定された場合、DNSは本番ALBへ解決され、サービスAのコード変更なしに既存のAPI契約と本番Bearer Tokenで直接接続できる。Service Bはプロキシ経由・直接ALB経由の両方でBearer認証を必須とし、直接経路が認証gateを迂回しないようにする。本番自体が停止している場合はSecondaryも不健全となり、切替だけでは復旧しない。

## 2. コンポーネント責務

| コンポーネント | 責務 | 失敗時の扱い |
|---|---|---|
| Service A | 画面/APIクライアント。通常の本番API契約のみを知る | 中継の存在・UATを知らない |
| Private API Gateway | private ingress、method/path、resource policy、payload制限 | 5xx/timeoutは中継障害として監視 |
| Lambda① | auth gate、prod同期転送、mask、AppConfig判定、SQS送信、構造化ログ | 本番応答を優先。mask/SQS失敗はUATだけ欠損 |
| SQS FIFO | UATバッファ、MessageGroup単位の順序、DLQ | UAT障害時も本番から隔離 |
| Lambda② | UAT認証付与、HTTP分類/再試行、failure queue、メトリクス | 永久失敗を隔離。重複はDBで吸収 |
| Lambda③ | Primary/Secondary個別probe、メトリクス、Lambda②異常時の対象ESM guard | probe障害はDNS切替と混同しない。guardは対象ESM ARNだけをDisabledにする |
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
    participant R as Lambda①
    participant P as Prod ALB/ECS
    participant Q as SQS FIFO
    participant F as Lambda②
    participant U as UAT ALB/ECS

    A->>DNS: api.example.internal
    DNS-->>A: Primary -> API Gateway VPCE
    A->>APIGW: HTTP API + Prod Bearer + Idempotency-Key
    APIGW->>R: Lambda proxy event
    R->>R: auth gate / correlation ID
    R->>P: same method/path/query/body + Prod auth
    P-->>R: production response
    alt Prod 401/403
        R->>R: mirror禁止理由を記録
    else 認証済み業務結果
        R->>R: AppConfig route判定
        R->>R: allowlist mask/HMAC
        R->>Q: masked message + group/dedup IDs
    end
    R-->>APIGW: production response only
    APIGW-->>A: production response only
    Q->>F: FIFO event
    F->>F: UAT config/Idempotency-Key
    F->>U: masked request + UAT auth
    U-->>F: status/result
```

Lambda①は本番応答・マスキング・SQS送信の全ての結果を確定させてからレスポンスを返す。レスポンス後のfire-and-forgetは使わない。SQS送信はp95増加300ms目標を守るため、通常hard deadlineを250msに設定して打ち切り、失敗理由をメトリクス/ログへ記録する。SQS送信が5回/60秒連続で失敗した場合はLambda①のmirror enqueue circuit breakerを30秒Openにし、その間はSQSへ接続せず`mirrorCircuitOpen`として本番応答を優先する。Prod成功後のSQS欠損はOutboxを対象外とするためベストエフォートであり、`prodAccepted`と`sqsSent`の差分をCorrelation IDで検知する。250msは性能試験で再評価するが、超過時に本番応答を待たせる実装は禁止する。

### 同期処理のtimeout budget

Lambda①はAPI Gateway統合8秒に対して7秒で強制終了し、Lambdaの残時間を使い切らない。目標予算は、Prod接続3秒、AppConfigのキャッシュ参照200ms、マスキング300ms、SQS送信250ms、レスポンス余裕500msとする。Lambda①/②は各コンテナ実行環境のモジュールキャッシュにAppConfig Data Planeのconfiguration tokenと検証済み設定を保持し、通常TTLを30秒、最大stalenessを60秒とする。cold startまたはsession失効時に`StartConfigurationSession`を1回だけ呼び、以後は`NextPollConfigurationToken`を使って`GetLatestConfiguration`を呼び、応答の`NextPollConfigurationToken`と`NextPollIntervalInSeconds`を次回へ保存する。TTL更新はsingle-flight lockで直列化し、token期限切れ時は新sessionを確立する。取得/署名/schema/version/期限検証失敗時はfail-closedで、last-known-goodを実行へ使わない。設定の伝播時間はTTLとAppConfig deployment状態をログへ記録する。SQS送信がhard deadlineを超えた場合も本番応答を優先する。

## 4. 障害系シーケンス

```mermaid
sequenceDiagram
    participant A as Service A
    participant DNS as Route 53 Failover
    participant R as Lambda①
    participant P as Prod B
    participant Q as SQS FIFO
    participant F as Lambda②
    participant U as UAT B

    A->>DNS: resolve api.example.internal
    DNS-->>A: Primary unhealthy -> Secondary Prod ALB
    A->>P: direct prod request (same contract)
    P-->>A: prod response
    Note over Q,U: UAT mirroring may stop during failover
    Q-->>F: messages can remain pending or be isolated
    F-->>Q: retry/failure queue/DLQ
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
      H[Lambda③ Health]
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
    DNS[Route 53 Private Hosted Zone<br/>api.example.internal]
    RP[relay-primary.example.internal<br/>Primary health alias]
    PD[prod-direct.example.internal<br/>diagnostic alias]
    HC[Route 53 Health Check Source<br/>HA profile: 3 AZ]
    SCH[EventBridge Scheduler]
    SNS[SNS alerts]
    DLQ[(SQS DLQ)]
    FQ[(SQS failure queue)]
    GB[(MirrorGroupBlocks)]
    Client[利用者] --> ALBA --> A
    A --> DNS
    DNS --> VPCE --> APIGW --> R
    RP --> VPCE
    DNS -.->|Secondary failover| ALBP
    PD --> ALBP
    R -->|VPC Peering| ALBP --> BP --> DBP
    R --> Q --> F
    F -->|VPC Peering| ALBU --> BU --> DBU
    R --> EP
    F --> EP
    H -->|diagnostic probes| VPCE
    H -->|direct prod probe| ALBP
    HC -->|HTTPS /readyz -> Prod /health| RP
    APP -.-> R
    APP -.-> F
    Q -.-> DLQ
    F -.-> FQ
    F -.-> GB
    SCH --> H
    H -.-> SNS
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
