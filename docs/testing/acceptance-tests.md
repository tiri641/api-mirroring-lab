# 受入テスト台帳（Phase 0初期版）

実施していないテストはすべて「未実施」。実際の結果・証跡は実行後に追記する。

| ID | 検証内容 | 要件 | 状態 | 証跡/課題 |
|---|---|---|---|---|
| TC-001 | 本番とUATへの正常API連携 | FR-004,006 | 未実施 | Phase 4 |
| TC-002 | 中継障害時5分以内復旧 | AV-001 | 未実施 | DNS/TTL実測 |
| TC-003 | UAT障害時本番継続 | AV-003 | 未実施 | Phase 8 |
| TC-004 | 本番p95増加 | PF-001 | 未実施 | baseline必要 |
| TC-005 | UAT遅延p95<=5秒 | PF-002 | 未実施 | Phase 8 |
| TC-006 | Correlation IDで原因特定 | AV-002 | 未実施 | Logs/SQS/DB |
| TC-007 | 同一resource順序 | PF-003 | 未実施 | parallel sender制約 |
| TC-008 | 重複冪等性 | AV-004 | 未実施 | DB transaction |
| TC-009 | transient retry | AV-005 | 未実施 | 429/5xx/timeout |
| TC-010 | permanent隔離 | AV-005 | 未実施 | failure queue |
| TC-011 | DLQアラート | OP-001 | 未実施 | CloudWatch/SNS |
| TC-012 | UAT負荷制御 | PF-004 | 未実施 | queue age/concurrency |
| TC-013 | PII masking | SE-001 | 未実施 | body/path/query/header |
| TC-014 | masking failure分離 | SE-001/AV-003 | 未実施 | prod続行 |
| TC-015 | auth credential分離 | SE-002 | 未実施 | IAM/Secrets |
| TC-016 | 機密ログ防止 | SE-003 | 未実施 | 全log sink |
| TC-017 | 重要度別アラート | OP-001 | 未実施 | alarm matrix |
| TC-018 | deploy rollback | OP-002 | 未実施 | ECS/Lambda alias |
| TC-019 | mirroring停止 | OP-003 | 未実施 | AppConfig/ESM |
| TC-020 | mirroring再開 | OP-003 | 未実施 | queue retention |
| TC-021 | 移行/切戻し | MG-001 | 未実施 | no downtime目標 |
| TC-022 | cost/delete | CO-001 | 未実施 | snapshot/log/endpoint |
| TC-023 | UAT CRUD業務結果 | QA-001 | 未実施 | DB assertion |
| TC-024 | Service A不変 | CT-001 | 未実施 | baseline hash |
| TC-025 | API互換性 | FR-003/QA-001 | 未実施 | contract |
| TC-026 | 未変更failover | AV-001/CT-001 | 未実施 | DNS + direct ALB |
| TC-027 | failover auth互換性 | SE-002 | 未実施 | TLS/Bearer/scope |
| TC-028 | Fault Injectionの本番隔離 | FR-012 | 未実施 | lab Role/allowlist/SCP/CloudTrail |

## 記録フォーマット

各テスト実施時は、前提条件、実行コマンド、時刻、期待結果、実結果、Pass/Fail/未実施、証跡、発見課題、改善案、対応要件IDを追記する。個人情報・Secret・生bodyは証跡へ保存しない。
