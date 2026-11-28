# AWSコスト概算（Phase 0）

## 1. 前提

これはAWS Pricing Calculatorの正式見積ではなく、Phase 0の構成判断用の概算である。リージョンは東京（ap-northeast-1）、Linux/x86_64 Fargate、On-Demand、720時間/月、USD/JPY=150、税・データ転送・無料利用枠・割引を除外する。Fargateは0.25 vCPU/0.5GB、RDSはdb.t4g.micro相当・20GB・Single-AZ、ログは少量と仮定する。2026年11月の実デプロイ前にAWS Pricing Calculatorとアカウントの無料利用枠で再計算する。

### ALB制約対応のラボ最小構成とHA構成

- 3 VPC、各2 AZ、Common/Prod/UATのprivate subnet。
- ALB制約対応ラボ最小: Service A、B Prod、B UATを各2 task（各AZに1 task）、0.25 vCPU/0.5GB。これは可用性を満たす本番構成ではない。
- 完全なシングルAZは採用不可。Application Load Balancerは異なる2 AZのサブネットを要求する。本プロファイルでは空AZを避けるため各AZにターゲットを置くが、これは可用性・運用上の選択であり、HAを意味しない。
- HA候補: 各サービス2 task/AZ（合計4 task）へ増やし、RDS Multi-AZ、Interface Endpoint 2AZを採用する。
- Internal ALB: A、B Prod、B UATの3台。Service AのNext.js画面をAWS上で提供する要件を採用するため、ラボ最小構成の見積に含める。画面をローカル実行へ切り替える場合だけ、Service A ECS/ALBを除く別プロファイルとして再計算する。
- RDS PostgreSQL: Prod/UATのdb.t4g.micro相当、各Single-AZインスタンス、DB subnet groupは2AZ。実運用Multi-AZは別料金。
- Interface Endpoint: Common 8サービス、Prod 4サービス、UAT 4サービス、ラボは各1 AZ = 16 endpoint ENI相当、HAは各2 AZ = 32 endpoint ENI相当。S3/DynamoDBはGateway Endpointで追加のEndpoint時間課金なし。カスタムメトリクスはEMF/Logsを使うためmonitoring endpointは追加しない。ラボでは2AZのECSから1AZのEndpoint/RDSへ到達するクロスAZ転送が発生し得るため、下表の固定費とは別に実測GBで計上する。
- Private CAは含めない。ラボ証明書は持ち込みACM証明書とし、Private CAを採用する場合は別途見積。

AWS公式の料金モデルは[Fargate](https://aws.amazon.com/fargate/pricing/)、[ALB](https://aws.amazon.com/elasticloadbalancing/pricing/)、[RDS PostgreSQL](https://aws.amazon.com/rds/postgresql/pricing/)、[PrivateLink](https://aws.amazon.com/privatelink/pricing/)、[VPC/NAT](https://aws.amazon.com/vpc/pricing/)で確認する。

## 2. 単価仮定と計算

| 項目 | 計算用仮定 | 1時間 |
|---|---:|---:|
| Fargate 6 task | 0.25 vCPU/0.5GB、合計約$0.093/h | $0.093 |
| ALB 3台 | $0.0225/h×3 + 低トラフィック時の計画LCU | $0.092 |
| RDS 2台 | db.t4g.micro相当 $0.025/h×2 | $0.050 |
| Interface Endpoint（ラボ1AZ） | $0.01/ENI-h×16 | $0.160 |
| Lambda/API GW/SQS/SNS | 低トラフィック想定 | $0.005〜0.030 |
| **小計** | データ量・ログを除く | **$0.400〜0.425** |

上記単価は計画用の丸め値で、東京の最新価格を確定するものではない。PrivateLinkはAZごとに時間課金とデータ処理課金、Fargateは要求vCPU/メモリ秒、ALBは時間+LCU、RDSはDB時間+ストレージ/backupで課金される。RDSは`db.t4g.micro`のCPU credit（Unlimited利用時）、20GBストレージ、backup retention 1日を別項目として扱う。

### 変動費の計画入力

初期見積では、API 10,000 requests/月、平均payload 50 KiB、SQS処理量20 GiB/月、CloudWatch Logs 1 GiB/月・保持7日、custom metrics 30本（standard resolution）、alarms 25本（metric reference 40個、composite 2個）、Dashboard 1個、Logs Insights検索1GiB/月、ECR 5イメージ/各500MB、S3 artifact 1GB、RDS backup 20GB、MirrorGroupBlocks 100MB・50,000 messages/月・1件あたりGet/Put/Update最大3回、クロスAZ転送5 GiB/月、外向き転送0 GiB/月を上限入力とする。ここでcross-AZ 5 GiBはECS-Endpoint 2 GiB、ECS-RDS 2 GiB、Peering 1 GiBの各方向別課金対象バイト合計であり、論理payload量とは別に記録する。Health Check Source 3 AZ、Private Endpoint Health Check、追加Endpoint、PITRは低コストプロファイルから除外し、HA別見積に分離する。これらは実績ではなく計画値であり、AWS Pricing Calculatorへ同じ入力を渡して正式再計算する。ログ量、SQS/PrivateLink GB、Route 53 query、KMS、ECR/S3、backup、cross-AZを含む総額が3,000円を超える場合は、予算通知ではなく稼働時間を短縮する。

この上限入力を再計算できるよう、変動費は次の単位で分離する。`月額 = quantity × unit price × duration`、GB課金はin/outを別方向で掛け、EMFのcustom metricはLogs取込・保存量として計上する。

| 変動項目 | 数量 | 計算単位 | 備考 |
|---|---:|---|---|
| CloudWatch Logs/EMF | 1 GiB/月 | 取込・保存 $/GiB | 7日保持 |
| CloudWatch alarms/metrics | 25 alarms / 30 series | 最新Pricingの月額単価 | EMF生成分を含む |
| SQS/API Gateway/Lambda | 10,000 request/月 | request単価 | payload 50 KiBを別計上 |
| PrivateLink処理 | 20 GiB/月 | processed GB単価 | Endpoint時間課金は固定小計へ含む |
| ECS↔Endpoint cross-AZ | 1.0 GiB in + 1.0 GiB out/月 | direction別GB単価 | 5 GiB総量のうち2 GiB。2AZ task→1AZ endpoint |
| ECS↔RDS cross-AZ | 1.0 GiB in + 1.0 GiB out/月 | direction別GB単価 | 5 GiB総量のうち2 GiB。RDS配置AZとtask AZを記録 |
| Common↔Prod/UAT peering | 0.5 GiB in + 0.5 GiB out/月 | direction別GB単価 | 5 GiB総量のうち1 GiB。VPC Peering転送 |
| RDS/ECR/S3/backup/DynamoDB | 20GB DB + 20GB backup + 2.5GB artifacts + PITR 0GB | storage単価 | 低コストprofileはPITR無効。CPU credit、final/manual snapshotを別確認 |
| Route 53/Secrets/AppConfig/SNS/KMS/DynamoDB | 実リクエスト数 | request/月単価 | DynamoDBはオンデマンド。Gateway Endpoint時間は追加なし |
| 価格/使用量 contingency | 固定費+上記実費の残余 | 目標総額との差額 | 低$70/月、高$60/月の保守枠。実費ではない |

計画枠は、固定費$288〜306/月 + 上記実費（初期入力で$12〜22/月） + contingency $60〜70/月である。$360〜398/月は各レンジを独立に組み合わせた理論範囲で、採用する保守的な端点は「低固定$288 + 低変動$12 + 高contingency$70 = $370」と「高固定$306 + 高変動$22 + 低contingency$60 = $388」の対応付けとし、$370〜388/月（約55,500〜58,200円）を表示する。contingencyを請求実績と混同せず、Cost Explorerで実績が取れた時点で削除する。

## 3. 稼働時間別

| 稼働 | 構成小計 | 150円/USD換算 | 備考 |
|---|---:|---:|---|
| 1時間 | $0.514〜0.539 | 約77〜81円 | 固定費に計画変動費・ログ・storage・cross-AZの上限入力を加えた概算 |
| 1日(24h) | $12.34〜12.94 | 約1,851〜1,941円 | 同上。実際の変動費はデータ量で変動 |
| 8時間 | $4.11〜4.31 | 約617〜647円 | 同上 |
| 1か月(720h) | $370〜388（ALB制約対応ラボ最小の保守的な計画値） | 約55,500〜58,200円 | 東京の最新単価・実績GBで再計算する |

HA候補（12 task、RDS Multi-AZ、Interface Endpoint 2AZ）は、提示単価を機械的に適用すると約$0.703〜0.728/h、720時間で約$506〜524/月（約75,900〜78,600円）である。RDS Multi-AZ、Private CA、追加Health Check Source、ログ/転送は別途増加する。旧見積の約$390〜430/月は中間プロファイルであり、完全なHA見積ではない。

HAでRTO判定を行う場合はCommon VPCのHealth Check Sourceを3 AZへ増やす。3 AZ source、fast health check、追加Endpoint/転送は上記HA候補へ未算入のため、HA試験前に別プロファイルとしてPricing Calculatorで再計算する。低コスト`lab-constrained`の月額55,500〜58,200円と混同しない。

上表の$0.514〜0.539/hは、固定小計$0.400〜0.425/hに、変動費・ログ・storage・cross-AZ転送の計画枠を加えた保守的な概算である。ストレージ、RDS backup、CloudWatch Logs/metrics、ECR、Route 53 hosted zone/query、Secrets、AppConfig、SNS、データ転送の実績が計画枠を超えれば増額する。Service A用ALBを除く場合は、Service Aをローカル実行する別プロファイルとしてタスク数・接続経路・費用を再計算し、構成図と要件を同時に更新する。現採用候補は3 ALB/6 taskを含む。

従来の「最小3 task・Endpoint 2AZで月約55,500〜58,200円」という数字は、ALB制約や変動費を含めた保守的な計画値として扱う。今回もALBは2AZ、ECSは各AZ 1 task、RDSはSingle-AZ、Interface Endpointは1AZとし、完全なシングルAZではない。固定費だけを抜き出すと約43,200〜45,900円/月だが、予算判断には上表の約55,500〜58,200円/月を使う。

## 4. NAT Gatewayとの比較

NAT GatewayはVPCごと・AZごとの時間課金、EIP、処理GB、外部egress、必要ならクロスAZ転送が発生する。VPC Peering経由で別VPCのNAT Gatewayを共有する構成は採用しない。ラボの6 NAT（3 VPC×2AZ）と16 Interface Endpoint（各1AZ）、HAの6 NATと32 Interface Endpointを同じ5 GiB/月入力で比較し、EndpointはService-specific fixed destination、NATは外向き経路とEIPを含めて再計算する。NATは外部egress経路を作るため、固定宛先制御と障害境界も弱くなる。

第一案はECR API/DKR、Logs、Secrets、SQS、AppConfig、execute-api Interface Endpoint + S3 Gateway EndpointでNATを使わない構成。Endpoint数を減らしてNATを使う案は、各VPCの必要台数、経路、処理GB、外部egressを別見積し、明示承認なしに採用しない。

## 5. 予算と残存課金

- 月額予算3,000円（計画上限$20）に対し、50%=1,500円、80%=2,400円、100%=3,000円でSNS通知する。
- AWS Budgetsは請求データ遅延があり、通知は利用を停止する上限ではない。予算超過前にリソースを自動削除する前提にしない。
- 短時間AWS検証の上限を月8時間、1回あたり最大8時間、`AutoDeleteAfter`を必須とする。起動前に予約枠と終了担当を記録し、終了後に削除Runbookと翌日Cost Explorer確認を実施する。これは費用上限を保証しない。
- Private CAはラボ見積から除外し、インポート証明書を使う。Private CAを採用する場合は固定費・証明書・OCSPを別予算で承認する。
- RDS削除時のfinal snapshot、手動snapshot、CloudWatch Logs、ECR images、S3 artifact、Private Hosted Zone、Interface Endpoint、NAT Gateway、Private CAは削除後も課金/保持が残る可能性がある。
- すべてのリソースに`Project=api-mirroring-lab`、`Phase`、`Environment`、`Owner`、`AutoDeleteAfter`タグを付ける。

## 6. 推奨運用プロファイル

1. Phase 1: Docker Compose + TestcontainersでAWS固定費なし。
2. AWS検証: 月8時間以内で予約した時間だけEndpoint/ECS/ALB/RDSを起動し、終了後にRunbookで削除/スナップショット確認。
3. 常時稼働HA: 月額3,000円の制約を外し、正式なAWS見積と承認を取得。
