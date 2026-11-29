# 要件トレーサビリティ

Phase 0時点の各要件を個別の受入テストへ対応付ける。グループ化による過剰な対応付けを避け、テスト実施結果は実環境・実行コマンド・証跡が揃うまで「未実施」とする。各TCの要件欄は[受入テスト台帳](../testing/acceptance-tests.md)と[個別記録](../testing/test-case-records.md)の双方で一致させる。

| 要件ID | 設計の正本 | 受入テスト |
|---|---|---|
| FR-001 | [基本設計](../architecture/basic-design.md)、[APIプロキシ](../design/api-proxy.md) | TC-001 |
| FR-002 | [基本設計](../architecture/basic-design.md)、[Phase計画](../plan/phase-0.md) | TC-031 |
| FR-003 | [OpenAPI契約](../api/service-b-v1.openapi.yaml)、[Service B契約](../api/service-b-contract.md) | TC-001, TC-025 |
| FR-004 | [基本設計](../architecture/basic-design.md)、[APIプロキシ](../design/api-proxy.md) | TC-001, TC-003 |
| FR-005 | [APIプロキシ](../design/api-proxy.md)、[リトライ・監視](../design/retry-observability.md) | TC-014, TC-019, TC-020, TC-032 |
| FR-006 | [マスキング](../design/masking-idempotency.md)、[SQSメッセージ](../design/sqs-message.md) | TC-001, TC-007, TC-012, TC-030 |
| FR-007 | [リトライ・監視](../design/retry-observability.md)、[SQSメッセージ](../design/sqs-message.md) | TC-009, TC-010, TC-012 |
| FR-008 | [SQSメッセージ](../design/sqs-message.md)、[Runbook](../operations/runbooks.md) | TC-029 |
| FR-009 | [ネットワーク/DNS/TLS](../design/network-dns-tls.md) | TC-034 |
| FR-010 | [ネットワーク/DNS/TLS](../design/network-dns-tls.md)、[Runbook](../operations/runbooks.md) | TC-002, TC-026, TC-035 |
| FR-011 | [リトライ・監視](../design/retry-observability.md)、[IAM](../design/iam-security.md) | TC-006, TC-011, TC-017, TC-034 |
| FR-012 | [IAM・セキュリティ](../design/iam-security.md)、[テスト戦略](../testing/test-strategy.md) | TC-028 |
| FR-013 | [APIプロキシ](../design/api-proxy.md)、[SQSメッセージ](../design/sqs-message.md) | TC-030, TC-037 |
| AV-001 | [ネットワーク/DNS/TLS](../design/network-dns-tls.md)、[リトライ・監視](../design/retry-observability.md) | TC-002, TC-026, TC-034, TC-035 |
| AV-002 | [リトライ・監視](../design/retry-observability.md)、[マスキング・冪等性](../design/masking-idempotency.md) | TC-006, TC-026 |
| AV-003 | [基本設計](../architecture/basic-design.md)、[APIプロキシ](../design/api-proxy.md) | TC-003, TC-014, TC-033, TC-037 |
| AV-004 | [マスキング・冪等性](../design/masking-idempotency.md)、[DB設計](../design/database.md) | TC-008 |
| AV-005 | [リトライ・監視](../design/retry-observability.md)、[SQSメッセージ](../design/sqs-message.md) | TC-009, TC-010 |
| PF-001 | [基本設計](../architecture/basic-design.md)、[テスト戦略](../testing/test-strategy.md) | TC-004 |
| PF-002 | [リトライ・監視](../design/retry-observability.md)、[テスト戦略](../testing/test-strategy.md) | TC-005 |
| PF-003 | [マスキング・冪等性](../design/masking-idempotency.md)、[SQSメッセージ](../design/sqs-message.md) | TC-007, TC-029 |
| PF-004 | [リトライ・監視](../design/retry-observability.md) | TC-012 |
| SE-001 | [マスキング・冪等性](../design/masking-idempotency.md)、[IAM](../design/iam-security.md) | TC-013, TC-014, TC-032, TC-033 |
| SE-002 | [IAM・セキュリティ](../design/iam-security.md)、[ネットワーク/DNS/TLS](../design/network-dns-tls.md) | TC-015, TC-027, TC-035 |
| SE-003 | [リトライ・監視](../design/retry-observability.md)、[IAM](../design/iam-security.md)、[Network/DNS/TLS](../design/network-dns-tls.md) | TC-016, TC-036 |
| SE-004 | [ネットワーク/DNS/TLS](../design/network-dns-tls.md) | TC-036 |
| OP-001 | [リトライ・監視](../design/retry-observability.md)、[Runbook](../operations/runbooks.md) | TC-011, TC-017, TC-032, TC-034 |
| OP-002 | [ADR-006](../adr/006-no-codedeploy.md)、[テスト戦略](../testing/test-strategy.md) | TC-018, TC-031, TC-035 |
| OP-003 | [リトライ・監視](../design/retry-observability.md)、[Runbook](../operations/runbooks.md) | TC-014, TC-019, TC-020, TC-032 |
| CO-001 | [コスト見積](../cost/estimate.md)、[ADR-008](../adr/008-lab-cost-profile.md) | TC-022, TC-036 |
| MG-001 | [移行手順](../operations/migration.md)、[Runbook](../operations/runbooks.md) | TC-021 |
| CT-001 | [移行手順](../operations/migration.md)、[Service A freeze](../testing/service-a-freeze.template.json) | TC-001, TC-024, TC-026 |
| QA-001 | [Service B契約](../api/service-b-contract.md)、[DB設計](../design/database.md)、[テスト戦略](../testing/test-strategy.md) | TC-007, TC-008, TC-023, TC-025 |

## トレーサビリティ検査条件

- Phase 0静的確認では `python3 scripts/verification/phase0-consistency.py` を実行し、受入台帳・個別記録・要件トレーサビリティ間のTC/要件集合、未実施状態、Markdownローカルリンク/コードフェンスを検査する。
- すべての要件IDとTC-001〜TC-037が表に存在し、存在しないIDがないこと。
- 各TCについて、本表、受入テスト台帳、個別記録の要件集合が完全一致すること。
- 各要件が少なくとも1件のTCに対応し、対応表にだけ記載された未定義のTCがないこと。
- 対応するテストの実施状態は、実際の実行証跡が得られるまで「未実施」とする。

## Phase 0で未検証の項目

- 実AWSでのPrivate Custom Domain + imported certificate + ALB共通SAN。
- Lambda③のCloudWatch metric health check、Private Hosted Zone Failoverの実際の伝播時間。
- Lambda/API Gateway/ALB/RDSの性能値、p95、p99、RTO。
- CDK Assertions、E2E、Testcontainers、CI/CD。実装Phaseで追加する。
- Fault Injectionの専用アカウント/Role、SCP/Deny、承認・期限・CloudTrailの実装。
- Lambda③ throttling/on-failure destination、Lambda⑤のSQS concurrency/visibility、DynamoDB lock競合のAWS実測。
