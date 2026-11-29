# ADR-003 3 VPCとVPC Peering

## 決定案

Common/Prod/UATの3 VPCをCIDR非重複で分離し、Common↔Prod、Common↔UATの2 Peeringだけを作る。Prod↔UATは接続しない。

## 理由

本番・UATの障害境界、RDS分離、Lambda①/②の宛先制限をネットワークで補強する。VPC Peeringは低遅延で学習目的に適し、Transit Gatewayより小規模構成を保守しやすい。

## トレードオフ

Peeringは非推移で、CIDR変更に弱い。将来VPC数が増える場合はTransit Gatewayを再評価する。各VPCでECR/Logs/Secrets Endpointを持つと固定費が増える。

\n
