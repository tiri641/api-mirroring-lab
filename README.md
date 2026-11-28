# api-mirroring-lab

非同期APIミラーリング基盤の技術検証・ハンズオン。現在は **Phase 0: 設計・実現可能性調査** であり、アプリケーション実装、AWSリソース作成、デプロイは未実施です。

リモートリポジトリ: <https://github.com/tiri641/api-mirroring-lab>（Phase 0調査時点の状態は、`docs/reviews/phase-0-design-review.md`に記録）

## Phase 0の判定

設計は「条件付き承認待ち」。Private API Gateway、Private Hosted Zone、Private Custom Domain、VPC Endpoint、VPC Peering、Internal ALBの組み合わせは成立する見込みですが、TLS証明書、Private Endpoint Health Check、料金、RTOは実環境での検証が必要です。

特に、要求された月額3,000円と常時稼働のAWS構成は両立しません。また、ALBを使う限り完全なシングルAZにはできないため、今回は「ALBは必須2AZ、ECSは各AZに最小1タスク、RDSはSingle-AZ、Interface Endpointは1AZ」の低コスト検証プロファイルを候補とします。詳細は [コスト見積](docs/cost/estimate.md) と [Phase計画](docs/plan/phase-0.md) を参照してください。

## 文書

- [要件整理・制約](docs/requirements/requirements.md)
- [トレーサビリティ](docs/requirements/traceability.md)
- [基本設計](docs/architecture/basic-design.md)
- [ネットワーク・DNS・TLS設計](docs/design/network-dns-tls.md)
- [API・プロキシ設計](docs/design/api-proxy.md)
- [マスキング・冪等性設計](docs/design/masking-idempotency.md)
- [リトライ・監視設計](docs/design/retry-observability.md)
- [IAM・セキュリティ設計](docs/design/iam-security.md)
- [ADR](docs/adr/README.md)
- [TDD・テスト戦略](docs/testing/test-strategy.md)
- [個別受入テスト記録テンプレート](docs/testing/test-case-records.md)
- [PRレビュー・機密情報レビュー](docs/reviews/pr-1-review.md)
- [受入テスト台帳](docs/testing/acceptance-tests.md)
- [移行・切り戻し方針](docs/operations/migration.md)
- [コスト見積](docs/cost/estimate.md)
- [Phase 0計画](docs/plan/phase-0.md)
- [設計レビュー記録](docs/reviews/phase-0-design-review.md)

## AWS操作の境界

`cdk bootstrap`、`cdk deploy`、`cdk destroy`、AWS負荷試験、障害試験、GitHub pushは、ユーザーの明示承認なしに実行しません。
