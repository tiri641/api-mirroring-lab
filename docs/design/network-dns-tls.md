# ネットワーク・DNS・TLS設計

## 1. VPCと経路

| VPC | CIDR | 主要リソース | Peering |
|---|---|---|---|
| Common | 10.0.0.0/16 | Internal ALB A、Service A、Lambda①②③④⑤、Lambda⑥ isolated subnet、API Gateway VPCE、ECR/Logs/Secrets/SQS/AppConfigData/Lambda endpoint、DynamoDB Gateway Endpoint、Route 53 Resolver DNS Firewall | Prod、UAT |
| Prod | 10.1.0.0/16 | Internal ALB、ECS B、RDS Prod、ECR/Logs/Secrets endpoints | Commonのみ |
| UAT | 10.2.0.0/16 | Internal ALB、ECS B、RDS UAT、ECR/Logs/Secrets endpoints | Commonのみ |

各VPCは2 AZのprivate app subnetとDB subnetを持つ。ECS serviceとLambda①〜⑤は選択した1 AZのprivate subnetだけを使い、Lambda⑥は同じAZのisolated subnetを使う。各ECS serviceは1 taskで稼働する。ALB subnetは各AZで`/27`以上かつ8個以上の空きIPを確保し、RDS DB subnet groupは2AZ以上にする。NAT Gatewayは第一案では使わず、各VPCにECR API/DKR Interface Endpoint、S3 Gateway Endpoint、CloudWatch Logs、Secrets Managerを置く。CommonにはさらにSQS、AppConfigData、Lambda control plane、execute-api Interface EndpointとDynamoDB Gateway Endpointを置く。AppConfig Data Plane clientだけが使うため、AppConfig control-plane Interface Endpointは作らない。Lambda②/⑤が`UpdateEventSourceMapping`やDLQ guardを実行する制御プレーン経路はLambda Interface Endpointを使用し、インターネット経路へフォールバックしない。Interface Endpointは`privateDnsEnabled=true`を明示し、各サービスの標準プライベート名をVPC内で解決する。カスタムメトリクスは`cloudwatch:PutMetricData`ではなくCloudWatch LogsのEMFを使うため、`monitoring` Interface Endpointは作成しない。今回の低コスト検証プロファイルではInterface Endpointを1AZに限定する。Internal ALBは異なる2AZのsubnetを要求するためALBだけは2AZだが、cross-zone routing先となるtargetは選択AZに1つだけで、選択AZ障害時はサービスが停止する。HA構成ではECS task、Endpointも2AZ以上へ拡張する。

単一AZラボのInterface EndpointはCommon 8、Prod 4、UAT 4、計16 endpoint-AZ。

VPC Peeringは非推移である。Common→Prod、Common→UATのルートだけを作り、Prod→UATのルートは作らない。CIDR重複はPeering作成前に検査する。

Lambda⑥ Payload GuardはCommon VPCのisolated subnetに接続したREQUEST authorizerで、Private API GatewayからLambda service integrationを介して呼ぶ。Lambda⑥ SGはegressなしで作成し、CloudWatch Logs VPCE SGへのTCP 443だけを追加許可する。Logs VPCE SGはLambda⑥ SGからのTCP 443だけを追加許可する。subnet route tableにNAT/Internet Gateway/public routeは置かず、VPC local/peering routeが存在してもLambda⑥ SGのegressでProd/UAT/その他resourceへの接続を拒否する。Gateway/Lambda Invoke自体はLambda service経由であり、関数間invokeにVPC内のENI/SG/routeは使わない。Lambda resource policyで対象REST API ARN/SourceArn/SourceAccountを限定する。実行Roleは指定Log Groupへの書込みだけで、steady stateではEC2 ENI権限を持たない。VPC attach/update時だけAWS公式要件のENI actionを一時付与し、attach完了後に除去してから通常デプロイへ戻す。権限除去を確認できない場合はデプロイを完了扱いにしない。

AWS LambdaはVPC未接続状態ではLambda管理VPCからpublic internetへ到達できるため、request headerを受け取るauthorizerをVPC外に置かない。[Lambda VPC接続](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc.html)の後もInternet Gateway/NATがなければpublic internetへは到達せず、CloudWatch Logsへの送信はLogs Interface Endpoint経由に限定する。LambdaのVPC接続に必要なENI permissionsはattach後にexecution roleから除去できることがAWS公式手順に記載されている。

## 2. SG境界

| 送信元 | 宛先 | Port | 許可理由 |
|---|---|---:|---|
| Approved Lab Client SG | Service A ALB SG | 443 | Common VPC内の専用検証clientからのUI/API利用のみ。operator access pathは実装前に固定し、public ingressは禁止 |
| Service A ALB SG | Service A task SG | 3000 | Next.js server。ALB SG sourceだけを許可 |
| Service A SG | API Gateway VPCE SG | 443 | 通常のDNS名経由の中継呼出し |
| Service A SG | Prod ALB SG | 443 | DNS failover時の直接本番接続 |
| Service A task SG | Common Secrets Manager VPCE SG | 443 | server-only Prod Bearerの取得 |
| Service A task SG | Common ECR/Logs VPCE SG | 443 | Fargate image pullとCloudWatch Logs |
| Lambda① SG | Prod ALB SG | 443 | 同期本番転送 |
| Lambda③ SG | API Gateway VPCE SG | 443 | Relay Primary readiness probe |
| Lambda③ SG | Prod ALB SG | 443 | 診断用の直接prod probe。Route 53自動判定とは分離 |
| Lambda③ SG | CloudWatch Logs/Lambda VPCE SG | 443 | Probe heartbeat/health metricのEMF logs、Lambda② Main ESMの停止と状態確認 |
| Lambda③ SG | Common DynamoDB Gateway Endpoint prefix list | 443 | Primary復旧hold-down状態の強整合読取・条件付き更新 |
| Prod ALB SG | Prod ECS task SG | 8080 | ALBでHTTPS終端後、private subnet内のHTTP target。Source SG限定 |
| Lambda① SG | SQS/Secrets/AppConfigData/Logs VPCE SG | 443 | AWS APIアクセス。業務宛先ではない |
| Lambda② SG | UAT ALB SG | 443 | 非同期UAT転送 |
| Lambda④ SG | UAT ALB SG | 443 | 承認済みfailure recordの手動replayのみ |
| Lambda④ SG | Common AppConfigData/Secrets/Logs VPCE SG | 443 | replay前の設定取得、UAT credential、構造化ログ |
| UAT ALB SG | UAT ECS task SG | 8080 | ALBでHTTPS終端後、private subnet内のHTTP target。Source SG限定 |
| Lambda② SG | SQS/Secrets/AppConfigData/Lambda/Logs VPCE SG | 443 | AWS APIアクセス。ESM制御を含む |
| Lambda⑤ SG | SQS/Lambda/Logs VPCE SG | 443 | DLQ guard、ESM停止、状態確認、EMF logs |
| Lambda⑤ SG | Common DynamoDB Gateway Endpoint prefix list | 443 | guard lock、sequence/failure state、lease sweepをEndpoint経由で参照/更新 |
| Lambda⑥ SG | Common CloudWatch Logs VPCE SG | 443 | Payload Guardのsanitized JSON logだけ。SG egressの唯一の許可先 |
| Lambda④ SG | Common DynamoDB Gateway Endpoint prefix list | 443 | replay対象台帳、GLOBAL/ROUTE53 gateをEndpoint経由で参照/更新 |
| Prod ECS task SG | Prod ECR/Logs/Secrets VPCE SG | 443 | Image pull、PIIサニタイズ済みログ、DB/token verifier取得 |
| UAT ECS task SG | UAT ECR/Logs/Secrets VPCE SG | 443 | Image pull、ログ、DB/token verifier取得 |
| ECS B SG | RDS同環境SG | 5432 | DBアクセス |

全Security Groupは`allowAllOutbound=false`とし、上表の宛先SG/portに加え、ECR image layer用S3 Gateway EndpointのAWS managed prefix listへの443だけを必要なtask SGへ許可する。DynamoDB Gateway EndpointはSGを持たない。Lambda SGからDynamoDBへは、route tableのGateway Endpoint routeとAWS managed DynamoDB prefix list向け443 egressで制御する。Interface Endpoint SGは許可したsource SGからの443 ingressだけを受ける。SGはstatefulなので応答用の逆方向ruleは追加しない。SGにdeny ruleは定義できないため、禁止経路はroute/peering/endpoint policyと許可ruleの不存在で実現する。ProdからUATへのPeering/route/name resolutionを作成しない。SG参照は同一AWS account/regionを前提とし、CIDR許可時は必要なprivate subnetだけに限る。

### Egress allowlist

Outboundは次の対応表だけを許可し、他の宛先へのegressは作らない。Interface Endpoint向けは同一VPC内Endpoint ENIのSG参照、Peering先ALB向けはALB SG参照を使う。ECR image layerのS3/DynamoDB通信はAWS managed prefix list宛443とし、Gateway Endpoint policyでも対象bucket/table/actionを絞る。

| Source SG | Egress destination | Port | 制約 |
|---|---|---:|---|
| Service A task | Common execute-api VPCE SG、Prod ALB SG、Common Secrets Manager/ECR API/ECR DKR/Logs VPCE SG | 443 | UAT ALB/VPCEなし |
| Service A task | Common S3 Gateway Endpoint managed prefix list | 443 | Fargate ECR image layer取得だけ |
| Service A ALB SG | Service A task SG | 3000 | listener target/health check向けegress。target health portと一致 |
| Lambda① | Prod ALB SG、Common SQS/Secrets Manager/AppConfigData/CloudWatch Logs VPCE SG | 443 | UAT向け経路なし。AppConfigはData Planeのみ |
| Lambda① | Common DynamoDB Gateway Endpoint prefix list | 443 | route tableでEndpoint経由に固定 |
| Lambda② | UAT ALB SG、Common SQS/Secrets Manager/AppConfigData/Lambda/CloudWatch Logs VPCE SG | 443 | Prod ALB向け経路なし |
| Lambda② | Common DynamoDB Gateway Endpoint prefix list | 443 | route tableでEndpoint経由に固定 |
| Lambda④ | UAT ALB SG、Common AppConfigData/Secrets Manager/CloudWatch Logs VPCE SG | 443 | manual replay先、実行ごとの`uatForwardingEnabled`取得、Secret、Logsだけ |
| Lambda④ | Common DynamoDB Gateway Endpoint prefix list | 443 | MirrorFailureRecords/MirrorGroupBlocks/ROUTE53/GLOBALの必要rowだけ |
| Lambda③ | Common execute-api VPCE SG、Prod ALB SG、CloudWatch Logs/Lambda VPCE SG | 443 | TLS検証付きhealth probe、Main ESM fail-closed停止だけ |
| Lambda③ | Common DynamoDB Gateway Endpoint prefix list | 443 | Primary復旧hold-down状態をroute tableでEndpoint経由に固定 |
| Lambda⑤ | Common SQS/Lambda/CloudWatch Logs VPCE SG | 443 | DLQ source/failure queue、allowlist ESM制御、ログだけ |
| Lambda⑤ | Common DynamoDB Gateway Endpoint prefix list | 443 | guard lock/lease sweepをroute tableでEndpoint経由に固定 |
| Lambda⑥ | Common CloudWatch Logs VPCE SG | 443 | isolated subnet、Logs endpointだけ。NAT/public route/Prod/UAT/その他egressなし |
| Prod ECS task | Prod RDS SG | 5432 | 同一環境DBのみ |
| Prod ALB SG | Prod ECS task SG | 8080 | listener targetとhealth checkのegress。target health portと一致 |
| Prod ECS task | Prod ECR API/ECR DKR/Logs/Secrets Manager VPCE SG | 443 | UAT/Common application endpointへ接続しない |
| Prod ECS task | Prod S3 Gateway Endpoint managed prefix list | 443 | Fargate ECR image layer取得だけ |
| UAT ECS task | UAT RDS SG | 5432 | 同一環境DBのみ |
| UAT ALB SG | UAT ECS task SG | 8080 | listener targetとhealth checkのegress。target health portと一致 |
| UAT ECS task | UAT ECR API/ECR DKR/Logs/Secrets Manager VPCE SG | 443 | Prod/Common application endpointへ接続しない |
| UAT ECS task | UAT S3 Gateway Endpoint managed prefix list | 443 | Fargate ECR image layer取得だけ |

HTTPSはService A/LambdaからALBまでで終端する。ALBからECS targetへのHTTP/8080はprivate subnet内に限定し、ECS task SGのingress sourceを環境別ALB SGだけにする。target側TLSを採る場合は、その証明書配布・更新方式とSecretsを別設計レビューし、現設計へ暗黙に追加しない。

全VPCで`enableDnsSupport=true`、`enableDnsHostnames=true`を有効化する。両VPC PeeringではDNS resolution（Requester/Accepter側）を有効化し、CommonからProd/UATのInternal ALB DNS名を解決できることを疎通試験で確認する。Prod→UATのルートと名前解決は許可しない。

### Route 53 Resolver DNS Firewall

各VPCに標準のRoute 53 Resolver DNS Firewall rule groupを関連付け、VPCごとのallowlistを先に評価し、最後に未登録domainをblockする。Private Hosted Zoneの許可名は完全一致の`api.example.internal`、`relay-primary.example.internal`、`prod-direct.example.internal`、`uat-direct.example.internal`とする。AWS APIはap-northeast-1の`api.ecr.ap-northeast-1.amazonaws.com`、`dkr.ecr.ap-northeast-1.amazonaws.com`、アカウント固有の`<account-id>.dkr.ecr.ap-northeast-1.amazonaws.com`、および配置VPCで実際に使う`logs`、`secretsmanager`、`sqs`、`appconfigdata`、`lambda`、`execute-api`各regional endpoint名だけを登録する。各Interface EndpointのCNAME chainに含まれる`vpce-...vpce.amazonaws.com`はCDK outputから得た完全なFQDNだけを追加する。ALB、RDS endpointも同様にCloudFormation/Describe outputの完全なFQDNを登録する。ECR image layer用S3は`prod-ap-northeast-1-starport-layer-bucket.s3.ap-northeast-1.amazonaws.com`だけを追加し、S3 Gateway Endpoint policyもこのbucket prefixに限定する。`*.amazonaws.com`、`*.vpce.amazonaws.com`など広いwildcardは許可しない。Domain redirection inspectionはCNAME chain全体を対象とし、その全targetもallowlistへ明示する。環境固有endpoint IDを得るまではruleを生成せず、未確認domainを許可しない。

DNS FirewallはVPC Resolverを通るDNS queryを制御する。Security GroupはAmazonProvidedDNSへのqueryを遮断できないため、Resolverを迂回する任意DNS先はSG egress allowlistとNATなしで到達不能にする。Firewall failure時はResolverをfail-closedとする。blocked-query logは専用Log Groupで7日保持し、Security roleだけが読める。QNAMEはalarm、通常ログ、証跡へ転記しない。低cardinalityの`DnsFirewallBlockedCount` metric filterはdomain名をdimensionにせずVPC単位で集計する。5分periodで1件以上はWarning（1/1）、同じVPCで10件以上が5分periodの3/5期間に継続した場合はSecurity Critical（3/5）とする。missing dataはnotBreachingとし、log delivery heartbeat欠測は別の運用監視でCriticalにする。Standard DNS Firewall query、domain list、CloudWatch Logsの費用を分けて見積もる。DNS Firewall Advancedは使用しない。

## 3. Private API Gateway

Private REST APIは`execute-api` Interface VPC Endpointからのみ到達させ、API Resource Policy、Private Custom Domain Policy、VPC Endpoint Policyの三層で`aws:SourceVpce`を制限する。API GatewayはVPC内に配置されないため、Service AのVPC内からVPCEへ接続する。2AZ labではPrivate Hosted ZoneのRoute 53 Failover recordにstandard-resolution CloudWatch metric health checkを使う。Private Endpoint Health CheckはHealth Check Sourceが3AZを要求し、CloudWatch metric health checkとのcalculated combinationもサポートされないため採用しない。CloudWatch metric health checkは同一accountのstandard-resolution metric、対応statistic、1/1 alarmに制約され、M-of-Nやmetric mathは使わない。Private Hosted ZoneでCloudWatch alarm data streamを利用できることはAWS公式仕様に記載されている。

Private Custom Domainは`api.example.internal`（業務failover名）と`relay-primary.example.internal`（Primary readiness probe専用）を作り、ALB直結名として`prod-direct.example.internal`、`uat-direct.example.internal`も作る。前2つは同じREST API・同じVPCEへDomain Name Access Associationし、API mappingはroot `/`から承認済みStageへ固定する。`relay-primary.example.internal/readyz`は認証不要・副作用なしで固定Prod `GET /health`まで確認して`ok`だけを返し、業務APIはBearer必須とする。`prod-direct.example.internal`はProd ALB、`uat-direct.example.internal`はUAT ALBへのA Aliasであり、health checker/Lambda②だけがそれぞれ利用する。Service AからUATへのSG/DNS経路は許可しない。Private Hosted ZoneはCommon VPCへ関連付け、Common内から4名を解決できることをCDK Assertionsと疎通試験で確認する。Hosted Zoneには`api.example.internal`と`relay-primary.example.internal`のA AliasをVPCE DNS名へ、`prod-direct.example.internal`と`uat-direct.example.internal`を各Internal ALB DNS名へ作り、resource policy、VPCE policy、証明書SANを固定する。AWS公式手順では、Private Custom Domainに証明書を設定し、VPCEと関連付け、Private Hosted ZoneからVPCE DNS名へA Aliasを作る。Prodの実体障害を判定する診断probeはLambda③から本番ALBへ別経路で行う。

## 4. Route 53 Failover

同じ名前・型・Failover IDのA Aliasを作る。

| Name / SetIdentifier | Alias target | Health / probe contract |
|---|---|---|
| `api.example.internal` / `Primary` | VPCE DNS（Private API） | CloudWatch metric health check `RelayPrimaryProbe`。Lambda③からTLS検証付き`/readyz` probe。standard-resolution 1/1、missing=unhealthy |
| `api.example.internal` / `Secondary` | Prod Internal ALB DNS | CloudWatch metric health check `ProdDirectProbe`と`EvaluateTargetHealth=true`の両方を必須とする。ALB target healthはHTTP/8080 `/health`（DB readiness） |
| `relay-primary.example.internal` / `Probe` | VPCE DNS | 通常のA Alias。Failover recordではなく、Primary Health Checkの宛先 |
| `prod-direct.example.internal` / `Probe` | Prod Internal ALB DNS | 通常のA Alias。Lambda③の診断用。Failover recordではない |
| `uat-direct.example.internal` / `RelayOnly` | UAT Internal ALB DNS | 通常のA Alias。Lambda②専用。Service Aからの到達・認証情報参照は禁止 |

共通名`api.example.internal`だけでなく、`relay-primary.example.internal`（VPCE→Private API→Lambda①の`/readyz`）と`prod-direct.example.internal`（Prod ALB→Service B `/health`）を個別にprobeする。Lambda③は1分Schedulerから両名を独立して呼び、TLS CA/hostname検証を行い、成功1/失敗0のstandard-resolution custom metricをEMFで毎回出す。PrimaryのCloudWatch alarmは`RelayPrimaryProbe`の1-minute period / 1 datapoint / threshold 1 / missing breachingとし、CloudWatch metric health checkのinsufficient-data statusはUnhealthyに設定する。Secondary recordは`ProdDirectProbe`の同条件health checkとALB `EvaluateTargetHealth=true`を両方要求し、clientから見たTLS/HTTP pathとALB target readinessを確認する。Route 53はCloudWatch Alarm stateではなくmetric data streamを評価する。Route 53 HTTPS checker自身はTLS certificateを検証しないため、Lambda③ probeは検証済みCAとhostnameを使う。`/readyz`は固定Prod `GET /health`（DB readinessを含む）を確認し、UAT/SQS/data mutationは行わない。ALB target groupはHTTP/8080 `/health`（同じProd DB readiness）とし、liveness専用`/healthz`をFailover判定に使わない。HTTPSはALBで終端し、ALB→ECSはprivate subnet内でALB SGからのみに許可する。Health Check IDs、alarm設定、Primary/Secondary recordの両条件、CA期限、metric欠測時のunhealthy扱いをCDK Assertionsと障害試験で確認する。

EventBridge Schedulerは1分scheduleでも配信精度が最大60秒であり、起動、Lambda処理、EMF取込み、CloudWatch評価、Route 53のDNS回答、Resolver/client cacheが連なるためRTO 1分を保証しない。Scheduleは`FlexibleTimeWindow=OFF`とし、target inputの`scheduledTime`へ`<aws.scheduler.scheduled-time>`を設定する。Primary probeが成功しても直ちにmetricを1へ戻さず、Lambda③は`MirrorCircuitState(PK=ROUTE53, SK=PRIMARY_RECOVERY)`に連続成功開始時刻、実際のprobe成功時刻、最後に処理したScheduler時刻、probe完了時刻`lastProbeAt`を強整合読取・条件付き更新で保持する。Schedulerの最大60秒配信精度、Lambda async event age60秒、30秒の余裕を合わせ、`scheduledTime`から150秒超のeventはmetricを発行しない。Primary probe失敗、前回scheduled timeから90秒超の欠測、実際の成功probe間隔が150秒超、またはDynamoDB制御状態の読取/更新失敗で安定期間を破棄し、Primary metricを0または欠測（Unhealthy）にする。scheduled timeと実測probe時刻の両方で300秒以上が経過し、その間のsuccess probeが連続した場合だけPrimary metricを1へ戻し、Route 53は自動failbackする。古い/重複Scheduler eventは状態を巻き戻さず、安定期間に加算しない。Lambda①/②はroute-control stateの`lastProbeAt`が150秒より古い、欠落、不正の場合もcontrol path staleと判断してミラーをfail-closedにする。これはhealth-checker停止時にUATの順序・状態が進むのを抑えるためのfreshness limitであり、150秒未満の自動検知を保証するものではない。5分はfailback hold-downであり、障害からSecondaryへ切り替えるRTOには含めない。

Primary `/readyz`は認証不要で固定Prod `/health`（DB readinessを含む）までを確認する。DNS自動切替の対象はRelay/API統合経路の障害であり、Bearer認証validatorの不一致だけではhealth metricを切り替えない。Lambda①の401/403は別の低カーディナリティmetric/alarmでWarning、継続時Criticalとして扱い、TC-027でRelay/直接接続双方の有効・無効Bearerを確認する。認証不整合時のRTOをRoute 53 failoverの保証範囲に含めない。

Lambda③はtimeout 20秒、Reserved Concurrency=2のhealth probe専用とし、Lambda⑤はtimeout 90秒、Reserved Concurrency=4、DLQ guard ESM MaximumConcurrency=2とする。Scheduler targetは`<aws.scheduler.scheduled-time>`を含むpayload、delivery retry 0、maximum event age 60秒とする。Lambda③/⑤の非同期設定は`MaximumRetryAttempts=0`・`MaximumEventAgeInSeconds=60`とし、OnFailure destinationを専用Standard SQS failure queueへ送る。Schedulerの配信精度60秒+Lambda async queue age60秒+30秒余裕を超える`scheduledTime` age 150秒超はstaleとしてmetricなしで終了する。AWSはthrottle/system error retryをattempt countだけでは停止せずevent ageまで続けるため、failure queue、`AsyncEventAge`、`AsyncEventsDropped`、probe heartbeat 2分欠測のいずれかでCritical通知する。AWSはSQS MaximumConcurrencyの最小値を2とし、source visibility timeoutをLambda timeoutの6倍以上にするよう推奨するため、DLQは540秒以上、Main queueはLambda②の30秒timeoutに対して180秒とする。Lambda⑤は1分Schedulerのstale lease sweep最大2実行とDLQ guard最大2実行を受け、DynamoDBの条件付きglobal lockでcritical sectionを直列化する。lock busyのDLQ itemはACKせず再配信する。低コストprofileはこのmetric health checkをRoute 53 Primary/Secondaryへ関連付けるが、RTO達成は未証明である。RTOは「障害注入時刻から、Secondary経由の新規TCPによる最初の認証付き非破壊API HTTP 200まで」と定義し、目標60秒、最大300秒、DNS TTL・既存接続・client retryを分けて実測する。連続3回HTTP 200は安定性の追加確認として別の時刻で記録し、RTO終点にはしない。
Scheduler delivery failure queueとLambda async OnFailure destinationは別の経路とし、Scheduler target RoleとLambda execution Roleにそれぞれ対象queue ARNへの`sqs:SendMessage`だけを与える。`MaximumRetryAttempts=0`でもLambda throttle/system error retryは最大event ageまで続くため、health-checker failure queue、`AsyncEventAge`、`AsyncEventsDropped`、probe heartbeat 2分欠測のいずれかでCritical通知する。Scheduler/async設定、両failure queue、Alarm動作はTC-034で検証する。

このlab profileではPrimary/Secondaryのprobe metricを同じLambda③とCommon VPCから発行する。Lambda③またはCommonの実行/endpoint経路全体が停止すると両metricが欠測し、両health checkがUnhealthyになる可能性があるため、DNSがSecondaryを返すとは仮定しない。TC-002のRTO測定はhealth-checker、Common VPC、VPCE、Resolverが利用可能な条件下でのRelay Lambda/API統合障害に限定する。AZ全停止を含めて自動切替を要求する構成では、独立した3AZ Private Endpoint Health Check Sourceなどへ設計を切り替え、CloudWatch metric health checkとの併用制約を踏まえて別途コスト・要件レビューする。health-checker control path障害でDNS回答が不適切な場合の運用fallbackは、二者承認付き`dns-override` workflowだけにする。workflowはFailover Alias pairをProd ALBへのSimple Aliasへ一括置換し、復旧後にIaC定義のpairを復元する。IAMはHosted Zone、`api.example.internal`、A record、CREATE/UPSERT/DELETEに制限するが、AliasTarget値はIAMで制限できないため、workflowは固定CDK output以外を受け付けない。これは手動承認を伴う限定運用で、自動failoverやRTO保証の代替ではない。

## 5. TLSと証明書

`example.internal`は公開DNSで検証できないため、公開ACM証明書のDNS検証は利用しない。Phase 0の候補は次の順である。

1. ハンズオン: ローカルラボCAが発行した`api.example.internal`、`relay-primary.example.internal`、`prod-direct.example.internal`、`uat-direct.example.internal`のSAN付き証明書をACMへインポートし、Service A/Lambdaのtrust storeへCA証明書を配布する。自動更新はなく、期限監視が必要。
2. 実運用: 既存社内PKI、またはAWS Private CAで上記SANを発行し、ACM/ALB/API Gatewayへ適用する。Private CA費用は本見積に含めず、別予算とする。

Private API Gateway、Prod ALB、UAT ALBはそれぞれ接続先DNS名のSANを持つ証明書で応答する。Service A、Lambda①、Lambda②、Lambda③、Lambda④はTLS 1.2以上、SNI/hostnameとSANを検証し、redirectを追随しない。`rejectUnauthorized=false`や任意CAの受入れは使わず、固定CA trust storeを検証する。証明書の期限監視、更新、切替、ロールバックをRunbook化し、証明書の秘密鍵をリポジトリへ保存しない。

## 6. AWS公式確認事項

- [Private REST APIs](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-private-apis.html)
- [Private custom domains](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-private-custom-domains.html)
- [Private custom domain tutorial](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-private-custom-domains-tutorial.html)
- [Private hosted zone failover](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-private-hosted-zones.html)
- [Private endpoint health checks](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/health-checks-private-endpoints.html)
- [Configuring failover in a private hosted zone](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-private-hosted-zones.html)
- [Route 53 health check types and CloudWatch metric constraints](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/health-checks-types.html)
- [How Route 53 chooses records with health checks](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/health-checks-how-route-53-chooses-records.html)
- [How Route 53 determines HTTPS health](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)
- [VPC peering limitations](https://docs.aws.amazon.com/vpc/latest/peering/vpc-peering-basics.html)
- [RDS subnet groups](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html)
- [Application Load Balancer subnets and Availability Zones](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/application-load-balancers.html)
- [Application Load Balancer target registration](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-register-targets.html)
- [Interface VPC endpoint subnets](https://docs.aws.amazon.com/vpc/latest/privatelink/interface-endpoints.html)
- [EventBridge Scheduler schedule precision](https://docs.aws.amazon.com/scheduler/latest/UserGuide/schedule-types.html)
- [EventBridge Scheduler context attributes](https://docs.aws.amazon.com/scheduler/latest/UserGuide/managing-schedule-context-attributes.html)
- [Route 53 Resolver DNS Firewall](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall.html)
- [DNS Firewall query logging](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/firewall-resolver-query-logs-configuring.html)
- [Route 53 record change batches are transactional](https://docs.aws.amazon.com/Route53/latest/APIReference/API_ChangeResourceRecordSets.html)
- [Route 53 record-set IAM condition keys](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/specifying-conditions-route53.html)
