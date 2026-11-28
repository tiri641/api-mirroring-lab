# 受入テスト台帳（Phase 0初期版）

実施していないテストはすべて「未実施」。実際の結果・証跡は実行後に追記する。

個別の前提条件、手順、期待結果、実結果、状態、証跡、課題、改善案は、[個別テスト記録テンプレート](test-case-records.md)にTCごとに記録する。

| ID | 検証内容 | 要件 | 状態 | 証跡/課題 |
|---|---|---|---|---|
| TC-001 | 本番とUATへの正常API連携 | FR-004,006 | 未実施 | Phase 4 |
| TC-002 | 中継障害時5分以内復旧 | AV-001 | 未実施 | HAプロファイルのみ。目標60秒/最大300秒、障害注入から新規認証API成功までを測定 |
| TC-003 | UAT障害時本番継続 | AV-003 | 未実施 | Phase 8。UAT停止、ESM guard、UAT ALB拒否でもProd継続 |
| TC-004 | 本番p95増加 | PF-001 | 未実施 | baseline比p95増加<=300ms、同一payload/サンプル数を固定 |
| TC-005 | UAT遅延p95<=5秒 | PF-002 | 未実施 | Phase 8 |
| TC-006 | Correlation IDで原因特定 | AV-002 | 未実施 | Logs/SQS/DB |
| TC-007 | 同一resource順序 | PF-003 | 未実施 | sequence/version契約、poison message後のblockedGroup、先行再送完了後の後続再開を確認 |
| TC-008 | 重複冪等性 | AV-004 | 未実施 | Idempotency-Key必須、5分超再送/DB transaction/鍵rotation中の旧version照合を含む |
| TC-009 | transient retry | AV-005 | 未実施 | 408/425/429/500/502/503/504/timeout。HTTPは最大4回、handler errorのSQS保護再受信は2回、業務HTTP試行で乗算しない |
| TC-010 | permanent隔離 | AV-005 | 未実施 | failure queue |
| TC-011 | DLQアラート | OP-001 | 未実施 | CloudWatch/SNS |
| TC-012 | UAT負荷制御 | PF-004 | 未実施 | queue age/concurrency |
| TC-013 | PII masking | SE-001 | 未実施 | body/path/query/header |
| TC-014 | masking/AppConfig failure分離 | SE-001/AV-003/FR-005 | 未実施 | Prod継続、SQS送信ゼロ、last-known-goodを実行に使わない |
| TC-015 | auth credential分離 | SE-002 | 未実施 | IAM/Secrets |
| TC-016 | 機密ログ防止 | SE-003 | 未実施 | API Gateway Access/Execution、Lambda、Service B、relay/direct ALBの全log sink。allowlist外のPII path/query、Authorization、bodyが記録されない |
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
| TC-028 | Fault Injectionの本番隔離 | FR-012 | 未実施 | 専用検証アカウント、allowlist/SCP/IAM Deny/CloudTrail |
| TC-029 | failure queue手動再送 | FR-008/PF-003 | 未実施 | 新deduplication ID、MirrorGroupBlocks、同一Group後続保留、UAT DB結果、監査記録、1メッセージ/Group各最大3回 |
| TC-030 | SQS payload上限 | FR-006/FR-013/SE-001 | 未実施 | AWS SDKのSendMessage入力単位でUTF-8 JSON本文、属性名、型、値を測定し、合計512KiB以下を許可、512KiB+1を拒否。SQS 1MiBを超えない |

## 記録フォーマット

各テスト実施時は、前提条件、実行コマンド、時刻、期待結果、実結果、Pass/Fail/未実施、証跡、発見課題、改善案、対応要件IDを追記する。個人情報・Secret・生bodyは証跡へ保存しない。
