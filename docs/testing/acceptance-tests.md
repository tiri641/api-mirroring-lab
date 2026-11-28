# 受入テスト台帳（Phase 0初期版）

実施していないテストはすべて「未実施」。実際の結果・証跡は実行後に追記する。

個別の前提条件、手順、期待結果、実結果、状態、証跡、課題、改善案は、[個別テスト記録テンプレート](test-case-records.md)にTCごとに記録する。

| ID | 検証内容 | 要件 | 状態 | 証跡/課題 |
|---|---|---|---|---|
| TC-001 | 本番とUATへの正常API連携 | FR-001, FR-004, FR-006, CT-001 | 未実施 | Phase 1でdirect CRUDを確認してService A freeze manifest/digestを記録後、Phase 4で同じService Aからrelay/UAT CRUDを確認 |
| TC-002 | 中継障害時5分以内復旧 | AV-001 | 未実施 | 共通health pathが稼働するlab条件。RTO判定はService Aと同じBearerを使う保護されたGET /users/{syntheticId}、公開/healthは使用しない。response body/ID/tokenを保存しない。目標60秒/最大300秒 |
| TC-003 | UAT障害時本番継続 | AV-003 | 未実施 | Phase 8。UAT停止、ESM guard、UAT ALB拒否でもProd継続 |
| TC-004 | 本番p95増加 | PF-001 | 未実施 | 2分warm-up後、同一payload/負荷でdirect/relay各1,000 request以上を計測。p50/p95/p99/平均/throughput/error rateを比較。各側1,000未満は評価不能 |
| TC-005 | UAT遅延p95<=5秒 | PF-002 | 未実施 | Lambda①受信からUAT API受信までを同一Correlation IDで記録。正常負荷の5分窓でsample 100件以上、各窓p95<=5秒。100件未満は評価不能、retry/障害窓と分離 |
| TC-006 | Correlation IDで原因特定 | AV-002 | 未実施 | relay internal、mask、SQS enqueue、SQS receive、Lambda② handler、UAT network、UAT app/DB、intentional stop、failover directを個別誘発し、errorType/CloudTrail/queue/DB/ingressPathの証跡で原因を1つに分類 |
| TC-007 | 同一resource順序 | PF-003 | 未実施 | Lambda①完了順を逆転し、SendMessage結果不明/台帳更新失敗後の再送、同一Idempotency-Key retry、sequence gap、DLQ guard、UAT version条件を試し、順序維持またはfail-closedを確認 |
| TC-008 | 重複冪等性 | AV-004 | 未実施 | 安定した同一Idempotency-Key retry、5分超再送、DB transaction、60日保持を確認。in-place HMAC key rotationは行わない |
| TC-009 | transient retry | AV-005 | 未実施 | 408/425/429/500/502/503/504/timeout。HTTPは最大4回、501/505等は隔離、handler errorのSQS保護再受信は2回、業務HTTP試行で乗算しない |
| TC-010 | permanent隔離 | AV-005 | 未実施 | failure queue |
| TC-011 | DLQアラート | OP-001 | 未実施 | CloudWatch/SNS |
| TC-012 | UAT負荷制御 | PF-004 | 未実施 | queue age/concurrency |
| TC-013 | PII masking | SE-001 | 未実施 | body/path/query/header、policyをまたぐ同一user IDのsemantic field一致、各opaque値128bit以上、決定性 |
| TC-014 | masking/AppConfig failure分離 | SE-001/AV-003/FR-005 | 未実施 | Prod継続、SQS送信ゼロ、last-known-goodを実行に使わない |
| TC-015 | auth credential分離 | SE-002 | 未実施 | IAM/Secrets、Lambda④のSQS/ESM権限なし |
| TC-016 | 機密ログ防止 | SE-003 | 未実施 | API Gateway Access/Execution、Lambda、Service B、relay/direct ALBの全log sink。allowlist外のPII path/query、Authorization、bodyが記録されない |
| TC-017 | 重要度別アラート | OP-001 | 未実施 | 各queue別arrival/terminal ACKの純減率でETA算定。arrival>=terminal ACKは無限大 |
| TC-018 | deploy rollback | OP-002 | 未実施 | ECS/Lambda alias |
| TC-019 | mirroring停止 | OP-003 | 未実施 | AppConfig/ESM |
| TC-020 | mirroring再開 | OP-003 | 未実施 | queue retention |
| TC-021 | 移行/切戻し | MG-001 | 未実施 | no downtime目標 |
| TC-022 | cost/delete | CO-001 | 未実施 | snapshot/log/endpoint、NAT標準データ転送料金の未価格化明記 |
| TC-023 | UAT CRUD業務結果 | QA-001 | 未実施 | DB assertion |
| TC-024 | Service A不変 | CT-001 | 未実施 | baseline hash |
| TC-025 | API互換性 | FR-003/QA-001 | 未実施 | method/path/schema/status/auth、UUIDv4、UAT opaque ID条件、PUT body/path ID一致、403/default error |
| TC-026 | 未変更failover | AV-001/CT-001 | 未実施 | DNS + direct ALB + 保護されたsynthetic user GET |
| TC-027 | failover auth互換性 | SE-002 | 未実施 | TLS/Bearer/scopeを保護された非破壊APIで確認。公開/healthは認証確認に使わない |
| TC-028 | Fault Injectionの本番隔離 | FR-012 | 未実施 | 専用検証アカウント、allowlist/SCP/IAM Deny/CloudTrail |
| TC-029 | failure queue手動再送 | FR-008/PF-003 | 未実施 | 未完了sequenceはLambda④専用Roleで再送。COMPLETEは業務結果照合後`RESOLVED_NO_REPLAY`とし再送しない。後続あり/不明は拒否。Lambda④にSQS/ESM権限なし |
| TC-030 | SQS payload上限 | FR-006/FR-013/SE-001 | 未実施 | AWS SDKのSendMessage入力単位でUTF-8 JSON本文、属性名、型、値を測定し、合計512KiB以下を許可、512KiB+1を拒否。SQS 1MiBを超えない |
| TC-031 | 本番/UAT同一イメージ昇格 | FR-002/OP-002 | 未実施 | ECR image digestと両ECS task definitionのdigest一致、環境設定・Secret分離を確認し、digest・実行時刻・証跡を記録 |
| TC-032 | PII pre-send leak detectorと緊急遮断 | SE-001/OP-001/OP-003 | 未実施 | synthetic sentinelをmasked envelopeに残す故障を注入し、SendMessageなし、値を含まない`PiiLeakDetected`、Global latch open、以後のLambda① enqueue拒否、queue policy/UAT ingressの二次遮断を確認 |
| TC-033 | 緊急latch read障害のfail-closed | SE-001/AV-003 | 未実施 | DynamoDB Global latch readをtimeout/denyし、Prod応答は継続、SQS登録/UAT転送は0件、原因metric/logにSecret/PIIがないことを確認 |
| TC-034 | Failover health-checker自身の障害 | AV-001/OP-001 | 未実施 | Scheduler/Lambda③失敗と90秒probe最大2実行にDLQ guardを重ね、ReservedConcurrency=3、failure queue/heartbeat Critical通知、両health state/DNS回答を確認。自動切替限界も記録 |
| TC-035 | health-checker障害時の承認DNS fallback | AV-001/SE-002/OP-002 | 未実施 | Prod正常性を確認後、二者承認workflowでFailover pairをProd ALB Simple Aliasへatomic置換し、新規TCPで検証。health path復旧後に元の2 Aliasへatomic復元し、IAM境界・approval・CloudTrail change ID・DNS/HTTP結果を証跡化 |

## 記録フォーマット

各テスト実施時は、前提条件、実行コマンド、時刻、期待結果、実結果、Pass/Fail/未実施、証跡、発見課題、改善案、対応要件IDを追記する。個人情報・Secret・生bodyは証跡へ保存しない。
