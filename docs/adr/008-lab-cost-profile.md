# ADR-008: 単一タスクの低コスト検証プロファイル

## 状態

提案。ユーザー承認待ち。

## 背景

月額3,000円と、3 VPC・ECS Fargate・Internal ALB・RDS・Private API Gatewayを常時稼働する構成は両立しない。検証中のタスク、DB、Interface Endpointを1 AZへ寄せる。Application Load Balancerは異なる2 AZのサブネットを要求するため、ALBだけは2 AZに配置する。ALBのcross-zone load balancingは既定で有効であり、ターゲットが1 AZに限られる構成でも他AZのALB nodeから転送できるが、AWS推奨の各enabled AZにhealthy targetを置く状態にはならず、可用性はない。

## 選択肢

1. ALBを含め完全なシングルAZへ縮小する（現行Internal ALB要件では成立しない）。
2. ALB要件を満たす2 AZの最小構成とし、RDS Single-AZ・Interface Endpoint 1AZで費用を抑える。
3. ECS、RDS、Interface Endpointを2 AZ冗長化し、本番想定のHA構成にする。
4. ALBをNLBまたは別方式へ置き換え、シングルAZ化する。

## 決定案

選択肢2を今回のハンズオン候補とする。

- 3 VPCは2 AZのサブネットを持つ。
- Internal ALBは2 AZのsubnetへ配置する。
- Service A、Prod、UATの各ECSサービスは選択した1 AZに1 taskずつ配置する（通常時計3 task）。ローリング更新中は一時的に追加taskが起動し得る。
- RDSは2 AZのDB subnet groupを使うが、DBインスタンスはSingle-AZとする。
- Interface Endpointは1 AZに限定する。Endpoint内訳はCommon 8、Prod 4、UAT 4の計16 endpoint-AZ。AppConfig control-plane endpointは使わず、Lambda control-plane endpointはESM guard用に含む。
- RDS Multi-AZ、Endpoint 2AZ冗長化、Private CA、NAT Gatewayは採用しない。

## 理由

既存要件のInternal ALBと同一API構成を維持し、AWS上のAPIプロキシ、VPC Peering、フェイルオーバー、SQS、ECS、RDSの検証を可能にするためである。ALBを置き換える設計変更を避ける。1 task/serviceへ絞った計画入力の基礎固定費は約$283.04/月で、ALB LCU使用枠$0〜17.28を加えた計画稼働費は約$283.04〜300.32/月（約42,460〜45,050円）。Secrets、CloudWatch metrics/alarms、Private Hosted Zone、API Gateway REST例、20GiB PrivateLink data processing、DNS Firewall query/domain-list費を含む既知項目へ20%予備費を加えた計画入力は約¥54,415〜57,525/月だが、RDS storage等を含む完全な総額でも上限値でもない。ユーザー提示の常時稼働最小構成レンジ¥55,500〜58,200/月との明細差は未解消のため、両方を暫定値として扱い、Calculatorで同じ前提を再計算する。これはCalculatorで確定した価格ではない。詳細は[コスト見積](../cost/estimate.md)を正本とし、Tokyoの現行料金をAWS Price List/Calculatorで作成前に再確認する。

## トレードオフと制約

- 月額3,000円には届かない。AWSは短時間だけ起動し、終了後に削除する運用を基本とする。
- 月額3,000円に合わせるには、起動時間だけでなくALB/Interface Endpoint等の時間課金リソースをセッション後に削除し、保存データ・Secrets・alarm等の残存費用を別途管理する必要がある。AWS Budgetsは上限を強制しない。
- ALBは2 AZだが各サービスのECS task、RDS、Interface Endpointは1 AZだけに配置するため、選択AZの障害でアプリケーション全体が停止する。ALBは各enabled AZにhealthy targetを持つ状態ではない。
- RDS subnet groupの2 AZは作成要件を満たすためのもので、Multi-AZフェイルオーバーを意味しない。
- Interface Endpointを1 AZに限定するため、該当AZ障害時はAWS APIアクセスが停止し得る。
- AV-001のRTO、フェイルオーバー、可用性評価は、この低コスト検証プロファイルの実測値として記録し、本番HAの達成値と混同しない。
- 選択肢4は元のInternal ALB要件を変更するため、今回採用しない。

## 参照

- [Application Load Balancers](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/application-load-balancers.html)
- [Register targets with an Application Load Balancer](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-register-targets.html)
- [Working with an RDS DB instance in a VPC](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html)
- [Configure an interface endpoint](https://docs.aws.amazon.com/vpc/latest/privatelink/interface-endpoints.html)
