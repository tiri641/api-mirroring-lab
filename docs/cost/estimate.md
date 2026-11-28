# AWSコスト概算（Phase 0）

## 1. 前提

これはAWS Pricing Calculatorの正式見積ではなく、Phase 0の構成判断用の概算である。リージョンは東京（ap-northeast-1）、Linux/x86_64 Fargate、On-Demand、720時間/月、USD/JPY=150、税・データ転送・無料利用枠・割引を除外する。Fargateは0.25 vCPU/0.5GB、RDSはdb.t4g.micro相当・20GB・Single-AZ、ログは少量と仮定する。2026年11月の実デプロイ前にAWS Pricing Calculatorとアカウントの無料利用枠で再計算する。

### ALB制約対応のラボ最小構成とHA構成

- 3 VPC、各2 AZ、Common/Prod/UATのprivate subnet。
- ALB制約対応ラボ最小: Service A、B Prod、B UATを各2 task（各AZに1 task）、0.25 vCPU/0.5GB。これは可用性を満たす本番構成ではない。
- 完全なシングルAZは採用不可。Application Load Balancerは異なる2 AZのサブネットを要求する。本プロファイルでは空AZを避けるため各AZにターゲットを置くが、これは可用性・運用上の選択であり、HAを意味しない。
- HA候補: 各サービス2 task/AZ（合計4 task）へ増やし、RDS Multi-AZ、Interface Endpoint 2AZを採用する。
- Internal ALB: A、B Prod、B UATの3台（AのALBは検証画面公開用。不要なら削除候補）。
- RDS PostgreSQL: Prod/UATのdb.t4g.micro相当、各Single-AZインスタンス、DB subnet groupは2AZ。実運用Multi-AZは別料金。
- Interface Endpoint: Common 8サービス、Prod 4サービス、UAT 4サービス、ラボは各1 AZ = 16 endpoint ENI相当、HAは各2 AZ = 32 endpoint ENI相当。S3はGateway Endpointで追加料金なし。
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

上記単価は計画用の丸め値で、東京の最新価格を確定するものではない。PrivateLinkはAZごとに時間課金とデータ処理課金、Fargateは要求vCPU/メモリ秒、ALBは時間+LCU、RDSはDB時間+ストレージ/backupで課金される。

## 3. 稼働時間別

| 稼働 | 構成小計 | 150円/USD換算 | 備考 |
|---|---:|---:|---|
| 1時間 | $0.400〜0.425 | 約60〜64円 | 固定月額・ストレージ除外。表示は小数第3位基準 |
| 1日(24h) | $9.60〜10.20 | 約1,440〜1,530円 | 同上 |
| 8時間 | $3.20〜3.40 | 約480〜510円 | 同上 |
| 1か月(720h) | $288〜306（ALB制約対応ラボ最小） | 約43,200〜45,900円 | ログ/転送/Storage別 |

HA候補（12 task、RDS Multi-AZ、Interface Endpoint 2AZ）は、提示単価を機械的に適用すると約$0.703〜0.728/h、720時間で約$506〜524/月（約75,900〜78,600円）である。RDS Multi-AZ、Private CA、追加Health Check Source、ログ/転送は別途増加する。旧見積の約$390〜430/月は中間プロファイルであり、完全なHA見積ではない。

ストレージ、RDS backup、CloudWatch Logs/metrics、ECR、Route 53 hosted zone/query、Secrets、AppConfig、SNS、データ転送を加えると月額は増える。Service A用ALBを削除しても数千円/月の削減に留まり、月3,000円には届かない。

なお、以前の「最小3 task・Endpoint 2AZで月約55,500〜58,200円」という数字は、単価計算上の下限試算であり、ALBの2AZターゲット要件を満たすデプロイプロファイルとしては採用しない。今回の採用候補は、ALB制約を満たしつつEndpointを1AZに抑えた約43,200〜45,900円/月である。

## 4. NAT Gatewayとの比較

NAT GatewayはVPCごと・AZごとの時間課金と処理GB課金が発生する。VPC Peering経由で別VPCのNAT Gatewayを共有する構成は採用しない。3 VPC×2AZで6台置くと、東京の計画単価$0.062/hなら約$0.372/h（約$268/月）だけで、Endpoint 32 ENIの計画値$0.320/hに近い。NATは外部egress経路を作るため、固定宛先制御と障害境界も弱くなる。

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
