# ADR-008: ALB制約対応の低コスト検証プロファイル

## 状態

提案。ユーザー承認待ち。

## 背景

月額3,000円と、3 VPC・ECS Fargate・Internal ALB・RDS・Private API Gatewayを常時稼働する構成は両立しない。完全なシングルAZへ縮小すれば費用を下げられるが、Application Load Balancerは異なる2 AZのサブネットを要求する。本プロファイルでは空AZを避けるため各AZにターゲットを置く。RDSもDB subnet groupに2 AZのサブネットを要求する。

## 選択肢

1. 完全なシングルAZへ縮小する。
2. ALB要件を満たす2 AZの最小構成とし、RDS Single-AZ・Interface Endpoint 1AZで費用を抑える。
3. ECS、RDS、Interface Endpointを2 AZ冗長化し、本番想定のHA構成にする。
4. ALBをNLBまたは別方式へ置き換え、シングルAZ化する。

## 決定案

選択肢2を今回のハンズオン候補とする。

- 3 VPCは2 AZのサブネットを持つ。
- Internal ALBは2 AZに配置する。
- 各ECSサービスは各AZに1 taskずつ配置する。
- RDSは2 AZのDB subnet groupを使うが、DBインスタンスはSingle-AZとする。
- Interface Endpointは1 AZに限定する。
- RDS Multi-AZ、Endpoint 2AZ冗長化、Private CA、NAT Gatewayは採用しない。

## 理由

既存要件のInternal ALBと同一API構成を維持し、AWS上のAPIプロキシ、VPC Peering、フェイルオーバー、SQS、ECS、RDSの検証を可能にするためである。ALBを置き換える設計変更を避けながら、固定費小計を約4.32万〜4.59万円/月、変動費・残存課金・価格変動の保守枠込み計画値を約5.55万〜5.82万円/月とする。

## トレードオフと制約

- 月額3,000円には届かない。AWSは短時間だけ起動し、終了後に削除する運用を基本とする。
- ALBは2 AZでも、RDSとInterface EndpointがSingle-AZ相当のため、AZ障害耐性はない。
- RDS subnet groupの2 AZは作成要件を満たすためのもので、Multi-AZフェイルオーバーを意味しない。
- Interface Endpointを1 AZに限定するため、該当AZ障害時はAWS APIアクセスが停止し得る。
- AV-001のRTO、フェイルオーバー、可用性評価は、この低コスト検証プロファイルの実測値として記録し、本番HAの達成値と混同しない。
- 選択肢4は元のInternal ALB要件を変更するため、今回採用しない。

## 参照

- [Application Load Balancers](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/application-load-balancers.html)
- [Register targets with an Application Load Balancer](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-register-targets.html)
- [Working with an RDS DB instance in a VPC](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html)
- [Configure an interface endpoint](https://docs.aws.amazon.com/vpc/latest/privatelink/interface-endpoints.html)
