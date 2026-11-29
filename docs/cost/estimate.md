# AWSコスト概算（Phase 0）

暗号化費用前提: CloudWatch Logsは標準service-managed encryption、SQS/DLQは`SSE-SQS`、RDS/Secrets ManagerはAWS管理KMS key、ECRは標準AES-256を使う。Customer managed KMS keyとSQS `SSE-KMS`は採用しない。AWS管理/SSE-SQS/service-owned keyの費用をCustomer managed keyの料金と混同せず、CMKまたはSSE-KMSへ変更する場合はkey月額料金とAPI利用料を再見積もりする。

## 1. 見積条件とプロファイル

東京リージョン（`ap-northeast-1`）、On-Demand、720時間/月、USD/JPY=150（計画換算rateでありcurrent FX quoteではない）、税・割引・無料枠を除く計画見積である。AWS Pricing Calculatorによる正式見積ではない。2026年11月29日時点の設計入力であり、作成承認前にAWS Price ListとCalculatorで再取得する。AWS料金は地域・使用量により変わり、Budgetsは上限を強制しない。

| リソース | `lab-constrained`（今回の候補） | HA比較プロファイル |
|---|---|---|
| VPC / AZ | 3 VPC、各2 AZ subnet | 3 VPC、各2 AZ subnet |
| ECS Fargate | Service A/Prod/UAT各1 task、計3 task、各0.25 vCPU/0.5GB | 各4 task、計12 task |
| ALB | Internal ALB 3台、各2 AZ | 同じ |
| RDS PostgreSQL | Prod/UAT各1台、Single-AZ、各20GB（計40GB） | 各Multi-AZ相当 |
| Interface Endpoint | Common 8、Prod 4、UAT 4、計16 endpoint-AZ | 同じ16 endpointを各2 AZ、計32 endpoint-AZ |
| NAT / CA | NATなし。Private CAなし、ラボCA証明書をimport | NATなし。Private CAは別見積 |

ALBのsubnetだけは異なる2 AZを指定する。Service A/Prod/UATの各ECSサービスは選択した1 AZに1 task、RDSとInterface Endpointも1 AZに置く。ALBのcross-zone load balancingは既定で有効なため、片方のAZにだけtargetがある状態でリクエストを転送できるが、各enabled AZにhealthy targetを置く構成より可用性が低く、選択AZの障害でサービス全体が停止する。これは検証専用のsingle-task profileであり、HA要件を満たさない（[ALBのAZ要件とcross-zone動作](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/application-load-balancers.html)）。

Interface Endpoint内訳は、CommonがECR API/DKR、CloudWatch Logs、Secrets Manager、SQS、AppConfigData、Lambda control plane、execute-apiの8つ。Prod/UATは各ECR API/DKR、Logs、Secrets Managerの4つ。AppConfig control-plane endpointはLambdaから呼び出さないため除外し、DynamoDB/S3はGateway Endpointを使う。Interface EndpointはAZ単位で時間課金とデータ処理課金が発生し、Gateway Endpointに時間課金はない（[AWS PrivateLink料金](https://aws.amazon.com/privatelink/pricing/)）。

## 2. 時間課金の計画入力

次の単価は構成比較のための概算入力であり、東京Price Listの取得結果とは扱わない。作成前に公式Price Listで再取得する。

| 項目 | 計算入力 | 月額（720h） |
|---|---:|---:|
| Fargate 3 task | 計 $0.046215/h（3 × (0.25×$0.05056 + 0.5×$0.00553)） | $33.27 |
| ALB 3台の基本時間 | 東京計画単価 $0.0243/ALB-h | $52.49 |
| ALB LCU | 0〜1 LCU/ALB、東京計画単価$0.008/LCU-h、計$0〜0.024/h | $0〜17.28 |
| RDS 2台のinstance時間 | 計 $0.050/h（db.t4g.micro相当） | $36.00 |
| Interface Endpoint | 16 endpoint-AZ × $0.014/h | $161.28 |
| **稼働時間に比例する基礎固定費** | **$0.393115/h** | **$283.04** |
| **ALB LCUの使用量枠** | **$0〜0.024/h** | **$0〜17.28** |
| **計画稼働費（基礎固定費+LCU枠）** | **$0.393115〜0.417115/h** | **$283.04〜300.32** |

ALBは基本時間とLCUを分けている。ALBは時間とLCUで課金され、Fargateは要求vCPU/メモリ/実行時間で課金される（[ALB料金](https://aws.amazon.com/elasticloadbalancing/pricing/)、[Fargate料金](https://aws.amazon.com/fargate/pricing/)）。RDSのstorage、backup、CPU creditはinstance時間に含めない。

### 稼働時間別

| 起動時間 | 基礎固定費 + LCU枠（計画稼働費） | 円換算 | 含まない費用 |
|---|---:|---:|---|
| 1時間 | $0.39〜0.42 | 約59〜63円 | 月次保管、API利用、ログ、データ処理 |
| 1日（24時間） | $9.43〜10.01 | 約1,415〜1,502円 | 同上 |
| 8時間 | $3.14〜3.34 | 約472〜501円 | 同上 |
| 1か月（720時間） | $283.04〜300.32 | 約42,460〜45,050円 | 変動費・予備費 |

短時間稼働の計画稼働費であり、停止中も残るDB storage、snapshot、Logs、Secrets、ECR、S3などは時間按分しない。Interface EndpointとALBは部分時間も時間単位で課金される。

## 3. 使用量課金・月次残存費

初期試算の月間入力はAPI 10,000 requests、平均payload 50 KiB、request-only約0.48GiB/月に対しPrivateLink処理20GiB/月を独立した保守的計画枠として仮置き（同値は10,000件×50KiBから導出したものではなく、応答・AWS API処理・余裕量を含むCalculator input）、CloudWatch Logs 1 GiB（保持7日）、custom metrics 30 series、alarm 25、Dashboard 1、Logs Insights検索1 GiB、ECR 5 image各500MB、S3 artifact 1GB、RDS storage計40GB、backup対象最大40GB、cross-AZ転送5 GiBとする。実測値ではなく、Calculatorへ入力する計画値である。

先行版に記載した「その他変動費$12〜22/月」は明細・料金根拠がなく、見積値として不適切なため撤回する。以下は確認できた料金の計画入力であり、Tokyoの現行Price List確認が必要な項目を未価格化として分離する。

| 項目 | 計画量・単価入力 | 月額計画値 | 状態 |
|---|---|---:|---|
| Secrets Manager | 13 secrets × $0.40/secret-month | $5.20 | AWS掲載単価。API callは別途 |
| CloudWatch custom metrics (EMF) | 30 series × $0.30/series-month | $9.00 | 掲載単価例。各dimension組合せでseries増加 |
| CloudWatch standard alarms | 25 alarm metrics × $0.10/alarm-month | $2.50 | 掲載単価例。composite alarm等は別 |
| Route 53 Private Hosted Zone | 1 zone × $0.50/month | $0.50 | AWS掲載単価。health check課金は構成をPrice Listで確認 |
| API Gateway REST | 10,000 requests × $3.50/millionの計算例 | $0.035 | 掲載例。東京単価・PrivateLinkは別確認 |
| PrivateLink data processing | 20 GiB × 約$0.01/GBの計画値 | 約$0.20 | 転送方向・対象endpoint・東京単価をPrice Listで確認 |
| Route 53 Resolver DNS Firewall | 3 VPCで月300万query × $0.60/million、3 VPC allowlist × 仮置き20 domain/VPC × $0.0005/domain-month | 約$1.83 | Standard ruleのみ。query数は未実測。blocked-query CloudWatch Logs費は別途未価格化 |
| その他API/使用量 | Lambda①〜⑥（Lambda⑥はCommon VPC isolated subnet、既存CloudWatch Logs VPCEを共有、追加Endpointなし、Secret/Prod/UAT/SQS/DynamoDB権限なし）、SQS（mirror/DLQ/failure/health-checker queues）、AppConfig、DynamoDB、SNS、Scheduler、CloudWatch Logs/Insights、RDS storage/backup、ECR、S3、転送、dashboard | 未価格化 | Tokyo現行単価・保持量が未確定。上記小計に含めない。Lambda⑥のVPC attach時だけ必要な一時ENI permissionはsteady state前に除去 |

掲載している計画単価を使ったSecrets/metrics/alarms/Hosted Zoneの算術小計は$17.20。API Gateway例、20GiB PrivateLink data processing、DNS Firewall 300万query/60 domain entryを加えた既知項目の算術小計は約$19.265だが、**総額ではない**。DNS Firewall標準query chargeは最初の10億queryまで$0.60/million、domain listは$0.0005/domain-monthで算出した。DNS Firewallの20 domain/VPCはコスト比較用の仮置き件数であり、[DNS設計](../design/network-dns-tls.md)のexact FQDNとCDK outputから実数を確定して再見積する。custom metricsは発行時間に応じた按分課金、Secrets/alarms/zone/domain listはリソースを残す期間に応じた課金となる。CloudWatchの無料枠・新規アカウントcreditは計算から除外し、利用できる場合の値引きとして扱う（[CloudWatch料金](https://aws.amazon.com/cloudwatch/pricing/)、[Secrets Manager料金](https://aws.amazon.com/secrets-manager/pricing/)、[Route 53料金](https://aws.amazon.com/route53/pricing/)、[Route 53 Resolver DNS Firewall料金](https://aws.amazon.com/route53/pricing/)、[API Gateway料金](https://aws.amazon.com/api-gateway/pricing/)）。

### 稼働パターン

下表の計画稼働費はECS/Fargate、ALB基本時間/LCU枠、RDS instance、Interface Endpointの稼働時間に比例する部分である。月内に1回だけ8時間起動するケースと、毎日8時間起動するケースを分ける。どちらも保存データ、Secrets、alarm、ログ、snapshot等を含む総額ではない。

| 稼働パターン | 基礎固定費 + LCU枠（計画稼働費） | 主要な継続費 | 合計の扱い |
|---|---:|---|---|
| 1時間 | $0.39〜0.42（約59〜63円） | 月次保持費・使用量課金は別 | 総額ではない |
| 24時間連続 | $9.43〜10.01（約1,415〜1,502円） | 同上 | 総額ではない |
| 月1回の8時間セッション | $3.14〜3.34（約472〜501円） | 13 secrets、25 alarms、PHZを残す場合、既知分で$8.20/月。30 custom metric seriesは8時間按分で約$0.10、API Gateway例は$0.035、20GiB PrivateLinkは約$0.20、DNS Firewallは300万query/60 domain entry想定で約$1.83 | 記載項目の部分小計は約$13.51〜13.70（約2,027〜2,055円）。RDS storage/Logs等は別 |
| 毎日8時間を30日 | $94.35〜100.11（約14,153〜15,017円） | 月次保持費・使用量課金は別 | 総額ではない |
| 720時間連続 | $283.04〜300.32（約42,460〜45,050円） | $19.265の既知項目と未価格化分を加算 | 総額はこれを上回る |

月1回8時間シナリオは、ECS/ALB/Interface Endpoint/RDS instanceを8時間だけ稼働させた後に時間課金リソースを削除する前提である。RDSは保持が承認された場合だけ暗号化済みmanual snapshotを取得し、取得完了を検証してからinstanceを削除する。計画上は重複するfinal snapshotを作らず、retained automated backupsは残さない。復元要件で別設定が必要なら保持期限と追加費用を承認する。手動snapshotは明示削除まで課金され得る（[RDSインスタンスの削除](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_DeleteInstance.html)）。RDSを停止保持する別運用は7日以内の手動再起動/再停止が必要で、自動起動後に再停止しなければ月残りのinstance時間が課金される。ALBとInterface EndpointはECS/RDSを停止しただけでは時間課金が止まらない。セッション終了時にこれらも削除する運用を採る場合、DNS/Peering/API関連の作り直し時間と残存データ保持費を別計上する。RDSを停止してもstorageとbackup/snapshotは課金対象のまま残り、停止状態は連続7日までで、その後RDSが自動起動する。月1回の8時間検証では、終了時に承認済みsnapshotを作ってDB instanceを削除し、次回session前にsnapshotからrestoreする運用を推奨する。instanceを停止状態で保持する場合は7日以内に再停止する担当者・期限をRunbookへ記録し、失念すれば残りの月でinstance時間課金が再開する。snapshot、storage、restore時間と作業時間は別途計上する（[RDS停止の制約](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_StopInstance.html)）。AWS Pricing Calculator/Price ListでRDS storage、Logs、SQS、Lambda、DynamoDB、AppConfig、Route 53 health check、ECR/S3、転送、証明書を含めた正式見積を行うまで、3,000円以内を保証しない。

### 常時稼働の計画幅

計画入力による算術小計の計画稼働費$283.04〜300.32に、Secrets/metrics/alarms/PHZ/API Gateway例/20GiB PrivateLink/DNS Firewallの既知費約$19.265を加えると約$302.31〜319.59/月（約45,346〜47,938円、税・未価格化分を除く）。既知項目へ設計上の20%予備費を適用すると約$362.77〜383.51（約54,415〜57,526円）だが、これは**RDS storage等を含む完全な総額ではなく、上限値でもない**。

ユーザー提示の常時稼働最小構成レンジは約¥55,500〜58,200/月である。DNS Firewall query費を3 VPC合計300万query、60 domain entryとして加えた現時点の明細ベース20%予備費込み既知項目は約¥54,415〜57,526/月で、下限・上限とも差が残る。未価格化のRDS storage/backup、Firewall blocked-query Logs、Lambda/SQS/AppConfig/DynamoDB、Route 53 health check、転送、税などを含めれば上振れし得るが、差額の根拠を確定できていないため、¥55,500〜58,200は暫定計画レンジとして併記し、Price List/Calculatorで同じ前提の内訳が一致するまで確定額として扱わない。最終値は東京の現行料金をCalculatorで確定し、未価格化項目と税を加えてから提示する。

### HA比較（未承認、概算）

各serviceを4 task、RDSをMulti-AZ相当、endpointを32 endpoint-AZにした場合の計画稼働費は概ね$0.806〜0.830/h（$580〜597/月）。使用量課金を加えたHA総額は未価格化であり、以前の変動費placeholderを加算した数値は採用しない。Private CA、追加監視、転送、backup増加も含まないため、実装承認前にCalculatorで再見積する。

## 4. NAT Gatewayとの比較

PrivateLinkはendpoint時間と処理GB、NAT Gatewayはgateway時間・処理GB・Public IPv4・標準データ転送で比較する。Private API Gatewayを利用するCommon VPCのexecute-api Interface EndpointはNAT案でも必須なので、NAT台数へ含めず別加算する（[AWS PrivateLink料金](https://aws.amazon.com/privatelink/pricing/)、[AWS VPC/NAT料金](https://aws.amazon.com/vpc/pricing/)）。下表は同じ20GiB/月を流す計画入力であり、東京の時間単価はCalculatorで再確認する。

| 案 | 固定時間課金の比較単位 | 20GiB/月の処理料 | 主なトレードオフ |
|---|---:|---:|---|
| Endpoint、1 AZ | 16 × $0.014/h = $161.28/月 | 約$0.20 | AWSサービス宛先に限定。一般Internet egressなし |
| NAT、1 AZ/VPC | 3 × ($0.062 NAT + $0.005 IPv4)/h + execute-api VPCE 1AZ $0.014/h = $154.80/月 | 約$1.24 NAT processing + 最大約$0.20 execute-api VPCE processing（計20GiBがendpoint経由の仮定）+ standard data transfer未価格化 | Private API用VPCEは必須。NATは各VPCの一般egress経路を作る |
| Endpoint、2 AZ | 32 × $0.014/h = $322.56/月 | 約$0.20 | endpoint AZ冗長化 |
| NAT、2 AZ/VPC | 6 × ($0.062 NAT + $0.005 IPv4)/h + execute-api VPCE 2AZ $0.028/h = $309.60/月 | 約$1.24 NAT processing + 最大約$0.20 execute-api VPCE processing（同上）+ standard data transfer未価格化 | Private API用VPCEは必須。NATは各AZの一般egress経路を作る |

上記の東京単価は計画用の仮定で、取得済みのAWS Calculator結果ではない。NATの台数は可用性を揃えた1台/AZ比較であり、1台だけを複数AZから共有する案はクロスAZ転送と障害範囲を別計算する。NAT案の標準データ転送料金は宛先・転送量が未確定のため未価格化であり、表の固定費・処理料小計に含まない。今回の第一案は、AWSサービスだけへ接続するInterface/Gateway Endpointであり、単価と転送量をPrice Listで再確認してから承認する。

## 5. Budgets・停止後の費用

- 暫定予算3,000円に対し、50%/80%/100%で1,500円/2,400円/3,000円のSNS通知を設定する。Budgetsは請求データ遅延があり、自動停止や上限保証ではない。
- 常時稼働は予算を大幅に超える。AWS検証は予約した時間だけ起動し、月8時間を運用目標とする。ALB/Interface Endpointもセッション後に削除し、必要なRDS snapshotだけを承認して保管する。8時間稼働費だけでは月額を表せず、保持費を加えても3,000円以内かCalculatorで確かめる。
- 停止後もRDS snapshot、CloudWatch Logs、ECR image、S3 artifact、Private Hosted Zone、Secrets Manager secret、Customer managed KMS key（採用する場合）、Private CA、未解放EIPなどが課金・保持される可能性がある。
- 全リソースへ`Project=api-mirroring-lab`、`Phase`、`Environment`、`Owner`、`AutoDeleteAfter`を付け、終了Runbookで残存課金を翌日に確認する。
