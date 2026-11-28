# ネットワーク・DNS・TLS設計

## 1. VPCと経路

| VPC | CIDR | 主要リソース | Peering |
|---|---|---|---|
| Common | 10.0.0.0/16 | Service A、Lambda①②③、API Gateway VPCE、SQS/Secrets/AppConfig endpoint | Prod、UAT |
| Prod | 10.1.0.0/16 | Internal ALB、ECS B、RDS Prod、ECR/Logs/Secrets endpoints | Commonのみ |
| UAT | 10.2.0.0/16 | Internal ALB、ECS B、RDS UAT、ECR/Logs/Secrets endpoints | Commonのみ |

各VPCはAZ-a/AZ-bのprivate app subnetとDB subnetを持つ。ALB subnetは各AZで`/27`以上かつ8個以上の空きIPを確保する。RDS DB subnet groupは2AZ以上にする。NAT Gatewayは第一案では使わず、ECR、S3 Gateway、DynamoDB Gateway、CloudWatch Logs（EMF含む）、Secrets Manager、SQS、AppConfig、AppConfigData、execute-apiの必要なEndpointを用途別に配置する。Interface Endpointは`privateDnsEnabled=true`を明示し、各サービスの標準プライベート名をVPC内で解決する。カスタムメトリクスは`cloudwatch:PutMetricData`ではなくCloudWatch LogsのEMFを使うため、`monitoring` Interface Endpointは作成しない。今回の低コスト検証プロファイルではInterface Endpointを1AZに限定する。Internal ALBは2AZが必須であり、空AZを避けるため各AZに少なくとも1つのターゲットを配置する。HA構成ではEndpointも2AZ以上へ拡張する。

VPC Peeringは非推移である。Common→Prod、Common→UATのルートだけを作り、Prod→UATのルートは作らない。CIDR重複はPeering作成前に検査する。

## 2. SG境界

| 送信元 | 宛先 | Port | 許可理由 |
|---|---|---:|---|
| Service A SG | API Gateway VPCE SG | 443 | 通常のDNS名経由の中継呼出し |
| Service A SG | Prod ALB SG | 443 | DNS failover時の直接本番接続 |
| Lambda① SG | Prod ALB SG | 443 | 同期本番転送 |
| Route 53 Health Check Source SG | API Gateway VPCE SG | 443 | HA Private Endpoint Health Checkの3 AZ sourceからのprobe |
| Lambda③ SG | Prod ALB SG | 443 | 診断用の直接prod probe。Route 53自動判定とは分離 |
| Prod ALB SG | Prod ECS task SG | 443 | 本番ALBからECSへのlistener/health check |
| Lambda① SG | SQS/Secrets/AppConfig/AppConfigData VPCE SG | 443 | AWS APIアクセス。業務宛先ではない |
| Lambda② SG | UAT ALB SG | 443 | 非同期UAT転送 |
| UAT ALB SG | UAT ECS task SG | 443 | UAT ALBからECSへのlistener/health check |
| Lambda② SG | SQS/Secrets/AppConfig/AppConfigData VPCE SG | 443 | AWS APIアクセス |
| ECS B SG | RDS同環境SG | 5432 | DBアクセス |
| Lambda/Service A SG | RDS SG | deny | DBへ直接接続させない |
| Prod VPC | UAT VPC | any | deny（経路なし） |

SG参照は同一AWSアカウント・同一リージョンの前提で使用し、他アカウント/リージョンへ拡張する場合は送信元private subnet CIDRを固定して再設計する。最終的にはReachability Analyzer相当の検証を追加する。CIDR許可を使う場合も必要な送信元サブネットだけに限定する。

全VPCで`enableDnsSupport=true`、`enableDnsHostnames=true`を有効化する。両VPC PeeringではDNS resolution（Requester/Accepter側）を有効化し、CommonからProd/UATのInternal ALB DNS名を解決できることを疎通試験で確認する。Prod→UATのルートと名前解決は許可しない。

## 3. Private API Gateway

Private REST APIは`execute-api` Interface VPC Endpointからのみ到達させ、API Resource Policy、Private Custom Domain Policy、VPC Endpoint Policyの三層で`aws:SourceVpce`を制限する。API GatewayはVPC内に配置されないため、Service AのVPC内からVPCEへ接続する。Private Endpoint Health CheckはCloudWatch Alarmベースではなく`EndpointType=PRIVATE`のHealth Checkに限定し、CloudWatch Alarmは通知・手動切替判断にだけ使う。Health Check Source、PHZ、VPCE、API Gatewayは同一AWSアカウント・同一リージョンに配置する。

Private Custom Domainは`api.example.internal`（業務failover名）と`relay-primary.example.internal`（Primary readiness probe専用）の2つを作る。両方を同じREST API・同じVPCEへDomain Name Access Associationし、API mappingはroot `/`から承認済みStageへ固定する。`relay-primary.example.internal/readyz`は認証不要・副作用なしで固定Prod `/health`まで確認して`ok`だけを返し、業務APIはBearer必須とする。Private Hosted ZoneはCommon VPCへ関連付け、同一AWSアカウント・同一リージョンのHealth Check SourceからAmazonProvidedDNS/Route 53 Resolverで両名を解決できることをCDK Assertionsと疎通試験で確認する。Private Hosted Zoneには両名のA AliasをVPCE DNS名へ作り、resource policy、VPCE policy、証明書SANを固定する。AWS公式手順では、Private Custom Domainに証明書を設定し、VPCEと関連付け、Private Hosted ZoneからVPCE DNS名へA Aliasを作る。Prodの実体障害を判定する診断probeはLambda③から本番ALBへ別経路で行う。

## 4. Route 53 Failover

同じ名前・型・Failover IDのA Aliasを作る。

| Name / SetIdentifier | Alias target | Health / probe contract |
|---|---|---|
| `api.example.internal` / `Primary` | VPCE DNS（Private API） | Private Endpoint Health Check: `relay-primary.example.internal`, HTTPS/443, `/readyz`, StringMatch=`ok`, 10秒/threshold2 |
| `api.example.internal` / `Secondary` | Prod Internal ALB DNS | `EvaluateTargetHealth=true`。ALB target healthはHTTPS/443 `/healthz`、Bearer不要・副作用なし |
| `relay-primary.example.internal` / `Probe` | VPCE DNS | 通常のA Alias。Failover recordではなく、Primary Health Checkの宛先 |
| `prod-direct.example.internal` / `Probe` | Prod Internal ALB DNS | 通常のA Alias。Lambda③の診断用。Failover recordではない |

共通名`api.example.internal`だけを監視しない。`relay-primary.example.internal`（VPCE→Private API→Lambda①の`/readyz`）と`prod-direct.example.internal`（Prod ALB→Service B `/healthz`）を個別probe名としてPHZに固定する。HAプロファイルの自動切替は3 AZに配置したPrivate Endpoint Health CheckをPrimary recordに関連付ける。Health Checkは`FullyQualifiedDomainName=relay-primary.example.internal`、`EnableSNI=true`、`Type=HTTPS_STR_MATCH`、`Endpoint=PRIVATE`、`Port=443`、`ResourcePath=/readyz`、`SearchString=ok`、interval 10秒、failure threshold 2、明示したHealth Check Source IDとする。`/readyz`は固定Prod `/health`を1秒以内で確認し、UAT/SQS/data mutationは行わない。SecondaryはInternal ALBの`EvaluateTargetHealth`で本番ターゲット健全性を判定する。Health Check Source SGからVPCE SGへの443、Lambda③ SGからProd ALB SGへの443を明示許可し、Health Check ID、Source SG、Primary/Secondaryの関連付けをCDK Assertionsで確認する。Private Endpoint Health CheckのHealth Check Sourceは通常3 AZを要求するため、HA検証時だけCommon VPCを3 AZへ拡張する。Health Check Source作成に必要なservice-linked roleは`AWSServiceRoleForRoute53PrivateHealthChecks`（`route53healthchecks.amazonaws.com`）であり、CDK実行Roleへ`iam:CreateServiceLinkedRole`を初回作成だけ条件付きで許可する。Sourceのsubnet変更は置換・再関連付けとしてRunbookへ記録する。低コストラボではLambda③を診断用とし、RTO合否を判定しない。`/readyz`が200でもProdの業務処理全体を保証しないため、Relay、Prod `/health`、Prod業務エラー、VPCE障害を個別に記録する。Route 53 AliasのTTLは任意設定せず、実際のtarget TTLを記録する。

SchedulerのLambda③は1分間隔でPrimary/Secondaryを個別に確認し、`RelayPrimaryProbe`、`ProdDirectProbe`、`ProbeErrorType`をCloudWatchへ送る。Lambda③にはCommon private subnetからVPCE/Prod ALBへ接続するSGとrouteを与える。Lambda③は診断・証跡用であり、HAプロファイルのRoute 53自動判定はPrivate Endpoint Health Checkに依存する。RTOは「障害注入時刻から、Secondary経由の新規TCPによる認証付き非破壊APIが成功するまで」と定義し、目標60秒、最大300秒、DNS TTL・既存接続・クライアントretryを分けて記録する。FailbackはPrimaryが5分安定してから手動承認する。

## 5. TLSと証明書

`example.internal`は公開DNSで検証できないため、公開ACM証明書のDNS検証は利用しない。Phase 0の候補は次の順である。

1. ハンズオン: ローカルラボCAが発行した`api.example.internal`、`relay-primary.example.internal`、`prod-direct.example.internal`、`uat-direct.example.internal`のSAN付き証明書をACMへインポートし、Service A/Lambdaのtrust storeへCA証明書を配布する。自動更新はなく、期限監視が必要。
2. 実運用: 既存社内PKI、またはAWS Private CAで上記SANを発行し、ACM/ALB/API Gatewayへ適用する。Private CA費用は本見積に含めず、別予算とする。

Private API Gateway、Prod ALB、UAT ALBはそれぞれ接続先DNS名のSANを持つ証明書で応答する。Service A、Lambda①、Lambda②、Lambda③はTLS 1.2以上、SNI/hostnameとSANを検証し、redirectを追随しない。`rejectUnauthorized=false`や任意CAの受入れは使わず、固定CA trust storeを検証する。証明書の期限監視、更新、切替、ロールバックをRunbook化し、証明書の秘密鍵をリポジトリへ保存しない。

## 6. AWS公式確認事項

- [Private REST APIs](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-private-apis.html)
- [Private custom domains](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-private-custom-domains.html)
- [Private custom domain tutorial](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-private-custom-domains-tutorial.html)
- [Private hosted zone failover](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-private-hosted-zones.html)
- [Private endpoint health checks](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/health-checks-private-endpoints.html)
- [VPC peering limitations](https://docs.aws.amazon.com/vpc/latest/peering/vpc-peering-basics.html)
- [RDS subnet groups](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html)
- [Application Load Balancer subnets and Availability Zones](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/application-load-balancers.html)
- [Application Load Balancer target registration](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-register-targets.html)
- [Interface VPC endpoint subnets](https://docs.aws.amazon.com/vpc/latest/privatelink/interface-endpoints.html)
