# 要件トレーサビリティ

Phase 0時点の設計要素と受入テストの対応を記録する。テストの実施結果は実環境・実行コマンド・証跡が揃うまで「未実施」とする。

| 要件群 | 設計文書 | 主な受入テスト |
|---|---|---|
| FR-001〜004 | [基本設計](../architecture/basic-design.md)、[API](../design/api-proxy.md) | TC-001, TC-023, TC-025 |
| FR-005, OP-003 | [API](../design/api-proxy.md)、[リトライ・監視](../design/retry-observability.md) | TC-014, TC-019, TC-020 |
| FR-006〜008, AV-002, AV-004〜005 | [マスキング・冪等性](../design/masking-idempotency.md)、[SQSメッセージ](../design/sqs-message.md)、[リトライ・監視](../design/retry-observability.md) | TC-006, TC-007, TC-008, TC-009, TC-010, TC-011, TC-012, TC-029, TC-030 |
| AV-003 | [基本設計](../architecture/basic-design.md)、[API](../design/api-proxy.md) | TC-003, TC-014 |
| FR-009〜010, AV-001 | [ネットワーク/DNS/TLS](../design/network-dns-tls.md) | TC-002, TC-026, TC-027 |
| FR-011, OP-001, SE-003 | [監視](../design/retry-observability.md)、[IAM](../design/iam-security.md) | TC-003, TC-006, TC-011, TC-016, TC-017 |
| SE-001〜002 | [マスキング](../design/masking-idempotency.md)、[IAM](../design/iam-security.md) | TC-013, TC-014, TC-015, TC-016, TC-027 |
| PF-001〜004 | [基本設計](../architecture/basic-design.md)、[テスト戦略](../testing/test-strategy.md) | TC-004, TC-005, TC-007, TC-012 |
| OP-002, CT-001 | [Phase計画](../plan/phase-0.md)、[移行](../operations/migration.md) | TC-018, TC-024, TC-026 |
| CO-001 | [コスト見積](../cost/estimate.md)、[移行](../operations/migration.md) | TC-022 |
| FR-012 | [IAM](../design/iam-security.md)、[テスト戦略](../testing/test-strategy.md) | TC-028 |
| FR-013 | [API](../design/api-proxy.md)、[SQSメッセージ](../design/sqs-message.md) | TC-030 |
| MG-001 | [移行](../operations/migration.md)、[Runbook](../operations/runbooks.md) | TC-021 |
| QA-001 | [API](../design/api-proxy.md)、[DB](../design/database.md)、[テスト戦略](../testing/test-strategy.md) | TC-023, TC-025 |

## Phase 0で未検証の項目

- 実AWSでのPrivate Custom Domain + imported certificate + ALB共通SAN。
- Private Endpoint Health CheckとFailoverの実際の伝播時間。
- Lambda/API Gateway/ALB/RDSの性能値、p95、p99、RTO。
- CDK Assertions、E2E、Testcontainers、CI/CD。実装Phaseで追加する。
- Fault Injectionの専用アカウント/Role、SCP/Deny、承認・期限・CloudTrailの実装。
