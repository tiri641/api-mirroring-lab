# ネットワーク・DNS・TLS設計

## 1. VPCと経路

| VPC | CIDR | 主要リソース | Peering |
|---|---|---|---|
| Common | 10.0.0.0/16 | Service A、Lambda①②③、API Gateway VPCE、SQS/Secrets/AppConfig endpoint | Prod、UAT |
| Prod | 10.1.0.0/16 | Internal ALB、ECS B、RDS Prod、ECR/Logs/Secrets endpoints | Commonのみ |
| UAT | 10.2.0.0/16 | Internal ALB、ECS B、RDS UAT、ECR/Logs/Secrets endpoints | Commonのみ |

各VPCはAZ-a/AZ-bのprivate app subnetとDB subnetを持つ。ALB subnetは各AZで`/27`以上かつ8個以上の空きIPを確保する。RDS DB subnet groupは2AZ以上にする。NAT Gatewayは第一案では使わず、ECR、S3 Gateway、CloudWatch Logs、Secrets Manager、SQS、AppConfig、AppConfigData、execute-apiの必要なEndpointを用途別に配置する。今回の低コスト検証プロファイルではInterface Endpointを1AZに限定する。Internal ALBは2AZが必須であり、空AZを避けるため各AZに少なくとも1つのターゲットを配置する。HA構成ではEndpointも2AZ以上へ拡張する。

VPC Peeringは非推移である。Common→Prod、Common→UATのルートだけを作り、Prod→UATのルートは作らない。CIDR重複はPeering作成前に検査する。

## 2. SG境界

| 送信元 | 宛先 | Port | 許可理由 |
|---|---|---:|---|
| Service A SG | API Gateway VPCE SG | 443 | 通常のDNS名経由の中継呼出し |
| Service A SG | Prod ALB SG | 443 | DNS failover時の直接本番接続 |
| Lambda① SG | Prod ALB SG | 443 | 同期本番転送 |
| Prod ALB SG | Prod ECS task SG | 443 | 本番ALBからECSへのlistener/health check |
| Lambda① SG | SQS/Secrets/AppConfig VPCE SG | 443 | AWS APIアクセス。業務宛先ではない |
| Lambda② SG | UAT ALB SG | 443 | 非同期UAT転送 |
| UAT ALB SG | UAT ECS task SG | 443 | UAT ALBからECSへのlistener/health check |
| Lambda② SG | SQS/Secrets VPCE SG | 443 | AWS APIアクセス |
| ECS B SG | RDS同環境SG | 5432 | DBアクセス |
| Lambda/Service A SG | RDS SG | deny | DBへ直接接続させない |
| Prod VPC | UAT VPC | any | deny（経路なし） |

SG参照が使える範囲は同一リージョン・同一アカウント等の条件をCDK実装前に確認し、最終的にはReachability Analyzer相当の検証を追加する。CIDR許可を使う場合も必要な送信元サブネットだけに限定する。

全VPCで`enableDnsSupport=true`、`enableDnsHostnames=true`を有効化する。両VPC PeeringではDNS resolution（Requester/Accepter側）を有効化し、CommonからProd/UATのInternal ALB DNS名を解決できることを疎通試験で確認する。Prod→UATのルートと名前解決は許可しない。

## 3. Private API Gateway

Private REST APIは`execute-api` Interface VPC Endpointからのみ到達させ、API Resource Policy、Private Custom Domain Policy、VPC Endpoint Policyの三層で`aws:SourceVpce`を制限する。API GatewayはVPC内に配置されないため、Service AのVPC内からVPCEへ接続する。

Private Custom Domainには`api.example.internal`を使い、Domain Name Access AssociationでVPCEと関連付ける。API mappingはroot `/`から承認済みStageへ固定する。Private Hosted ZoneのレコードはVPCEのDNS名へ解決する。AWS公式手順では、Private Custom Domainに証明書を設定し、VPCEと関連付け、Private Hosted ZoneからVPCE DNS名へA Aliasを作る。

## 4. Route 53 Failover

同じ名前・型・Failover IDのA Aliasを作る。

| Record | Alias target | Health |
|---|---|---|
| Primary | API Gateway用VPCE / primary private endpoint | HAプロファイルではPrivate Endpoint Health Check |
| Secondary | Prod Internal ALB | `EvaluateTargetHealth=true` + 個別probe |

共通名`api.example.internal`だけを監視しない。`relay-primary.example.internal`と`prod-direct.example.internal`を個別probe名として用意し、Lambda③は認証不要の`/health`だけを確認する。HAプロファイルの自動切替はPrivate Endpoint Health Check（10秒、failure threshold 2）を採用候補として固定し、Health Check ID、Health Check Source SG、Primary/Secondaryの関連付けをCDK Assertionsで確認する。Private Endpoint Health CheckのHealth Check Sourceは通常3 AZを要求するため、HA検証時だけCommon VPCを3 AZへ拡張する。低コストラボではLambda③を診断用とし、RTO合否を判定しない。

SchedulerのLambda③は1分間隔でPrimary/Secondaryを個別に確認し、`RelayPrimaryProbe`、`ProdDirectProbe`、`ProbeErrorType`をCloudWatchへ送る。Lambda③は診断・証跡用であり、HAプロファイルのRoute 53自動判定はPrivate Endpoint Health Checkに依存する。RTOは「障害注入時刻から、Secondary経由の新規TCPによる認証付き非破壊APIが成功するまで」と定義し、目標60秒、最大300秒、DNS TTL・既存接続・クライアントretryを分けて記録する。FailbackはPrimaryが5分安定してから手動承認する。

## 5. TLSと証明書

`example.internal`は公開DNSで検証できないため、公開ACM証明書のDNS検証は利用しない。Phase 0の候補は次の順である。

1. ハンズオン: ローカルラボCAが発行した`api.example.internal`、`relay-primary.example.internal`、`prod-direct.example.internal`のSAN付き証明書をACMへインポートし、Service A/Lambdaのtrust storeへCA証明書を配布する。自動更新はなく、期限監視が必要。
2. 実運用: 既存社内PKI、またはAWS Private CAで上記SANを発行し、ACM/ALB/API Gatewayへ適用する。Private CA費用は本見積に含めず、別予算とする。

Private API GatewayとProd ALBは同じDNS名のSANを持つ証明書で応答する。Service Aは`rejectUnauthorized=false`を使わず、CA trust storeを検証する。証明書の秘密鍵をリポジトリへ保存しない。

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
