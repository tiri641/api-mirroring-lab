# api-mirroring-lab

非同期APIミラーリング基盤の技術検証・ハンズオン。Phase 1としてService A/BとPostgreSQLのローカル直接連携を検証中です。AWSリソース作成とデプロイは未実施です。

リモートリポジトリ: <https://github.com/tiri641/api-mirroring-lab>（Phase 0調査時点の状態は、`docs/reviews/phase-0-design-review.md`に記録）

## Phase 0の判定

設計は「条件付き承認待ち」。Private API Gateway、Private Hosted Zone、Private Custom Domain、VPC Endpoint、VPC Peering、Internal ALBの組み合わせは成立する見込みですが、TLS証明書、CloudWatch metric health check、料金、RTOは実環境での検証が必要です。

要求された月額3,000円と常時稼働のAWS構成は両立しません。費用を抑える候補は「ALB subnetだけ必須2AZ、Service A/Prod/UATの各ECS serviceは1 AZに1 task、RDSはSingle-AZ、Interface Endpointは1 AZ」です。これはsingle-taskの非HA構成で、AZ障害時の停止を許容する前提です。ALBを含む完全なsingle-AZ構成ではありません。見積書は未価格化項目を明示し、AWS Calculatorで確定するまで上限額を示しません。詳細は [コスト見積](docs/cost/estimate.md) と [Phase計画](docs/plan/phase-0.md) を参照してください。

## 文書

- [Phase 1ローカル起動・検証手順](docs/operations/phase-1-local.md)
- [Phase 1検証記録](docs/testing/phase-1-record.md)
- [要件整理・制約](docs/requirements/requirements.md)
- [トレーサビリティ](docs/requirements/traceability.md)
- [基本設計](docs/architecture/basic-design.md)
- [ネットワーク・DNS・TLS設計](docs/design/network-dns-tls.md)
- [API・プロキシ設計](docs/design/api-proxy.md)
- [Service B API契約とOpenAPI 3.1](docs/api/service-b-contract.md)
- [マスキング・冪等性設計](docs/design/masking-idempotency.md)
- [リトライ・監視設計](docs/design/retry-observability.md)
- [IAM・セキュリティ設計](docs/design/iam-security.md)
- [ADR](docs/adr/README.md)
- [TDD・テスト戦略](docs/testing/test-strategy.md)
- [個別受入テスト記録テンプレート](docs/testing/test-case-records.md)
- [PRレビュー・機密情報レビュー](docs/reviews/pr-1-review.md)
- [Phase 0設計整合性チェック表](docs/reviews/phase-0-consistency-matrix.md)
- [受入テスト台帳](docs/testing/acceptance-tests.md)
- [移行・切り戻し方針](docs/operations/migration.md)
- [コスト見積](docs/cost/estimate.md)
- [Phase 0計画](docs/plan/phase-0.md)
- [設計レビュー記録](docs/reviews/phase-0-design-review.md)

## AWS操作の境界

`cdk bootstrap`、`cdk deploy`、`cdk destroy`、AWS負荷試験、障害試験、GitHub pushは、ユーザーの明示承認なしに実行しません。
