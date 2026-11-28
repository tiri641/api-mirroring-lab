# PR #1 レビュー記録

## 対象

- PR: [Phase 0：非同期APIミラーリング基盤の設計・実現可能性調査](https://github.com/tiri641/api-mirroring-lab/pull/1)
- 初回レビュー対象SHA: `150b2fe`
- レビュー役割: Architect、Code Review、Security Review、SRE Review、Cost Review
- 方針: レビューエージェントは読み取り専用。Critical/Highを残したままmergeしない。

## 初回レビュー結果

初回レビューは全役割で「条件付き未承認」または「Request changes」だった。Critical/Highの主な論点は以下のとおり。

| 分類 | 主な論点 | 対応方針 |
|---|---|---|
| Security | 認証結果確定前のSQS登録、ALBログへのPII、AppConfig/OIDC/Fault Injectionの境界、IDのPII混入 | 順序、opaque ID、設定writer分離、OIDC条件、検証アカウント/allowlistを設計へ追加 |
| SRE | RTO方式、ミラー欠損RPO、retry/visibility timeout、順序保証、failover/failback | HA検証プロファイルとラボプロファイルを分離し、数値・証跡・ベストエフォート境界を明記 |
| Architect | Lambda timeout、ALB→ECS SG、VPC DNS、API mapping、TLS SAN、図の経路 | 設計本文・図・検証条件を具体化 |
| Cost | Private CA除外、NATのVPC単位、削除残存課金、短時間稼働上限、HA費用 | ラボ/HAの費用を分離し、月8時間上限・削除台帳・別予算を追加 |
| Code | 受入テストと要件ID、停止flag、failure queue、削除Runbook、Service A server-only | トレーサビリティ、キュー表、状態遷移、削除確認、Secret境界を追加 |

## 修正内容

- 本番401/403を受けた場合はSQS登録しない順序へシーケンス図と本文を変更。
- API Gateway 8秒、Lambda① 7秒、Prod 3秒、AppConfig 200ms、mask 300ms、SQS 1秒のtimeout budgetを追加。
- Lambda②のHTTP timeout、overall deadline、Visibility timeout 180秒、DLQ `maxReceiveCount=3`を追加。
- `api.example.internal`のFailover時もService B側でBearer認証を必須化。
- Private Endpoint Health CheckをHAプロファイルの自動切替候補として固定し、低コストラボではRTO合否を判定しないと明記。
- `prodAccepted - sqsSent`、Failover欠損期間、Outbox対象外のベストエフォートRPOを明記。
- AppConfig writer Role、JSON Schema、version/last-known-good、有限policy ID、CloudTrailを追加。
- OIDCの`aud`/`sub`、protected Environment、Role分離、Fault Injectionの専用境界を追加。
- ALBアクセスログのraw URL前提を修正し、path/queryの非PII契約とHMAC opaque IDを追加。
- VPC DNS、Peering DNS resolution、ALB→ECS SG、API mapping、ALB subnet条件、TLS SANを追加。
- failure queue/DLQ/manual replayのキュー構成、ACK条件、保持期間を固定。
- 要件ID `MG-001`、`CT-001`、`QA-001`、`FR-012`のトレーサビリティとTC-028を追加。
- 削除Runbookにタグ棚卸し、依存順、残存課金、翌日確認を追加。

## 修正後の判定

修正後に同じ独立役割で再レビューし、Critical/Highがないことを確認してからmergeする。AWS実環境、CDK、テスト、RTO、最新価格はPhase 1以降の実測対象であり、未実施を成功扱いにしない。
