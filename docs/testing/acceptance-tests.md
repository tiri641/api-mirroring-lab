# 受入テスト台帳（Phase 0初期版）

実施していないテストはすべて「未実施」。実際の結果・証跡は実行後に追記する。

個別の前提条件、手順、期待結果、実結果、状態、証跡、課題、改善案は、[個別テスト記録テンプレート](test-case-records.md)にTCごとに記録する。

| ID | 検証内容 | 要件 | 状態 | 証跡/課題 |
|---|---|---|---|---|
| TC-001 | 本番とUATへの正常API連携 | FR-001/FR-003/FR-004/FR-006/CT-001 | 未実施 | Phase 1でdirect CRUDを確認してService A freeze manifest/digestを記録後、Phase 4で同じService Aからrelay/UAT CRUDを確認 |
| TC-002 | 中継障害時5分以内復旧 | AV-001/FR-010 | 未実施 | 共通health pathが稼働するlab条件。RTO判定はService Aと同じBearerを使う保護されたGET /users/{syntheticId}、公開/healthは使用しない。response body/ID/tokenを保存しない。目標60秒/最大300秒 |
| TC-003 | UAT障害時本番継続 | FR-004/AV-003 | 未実施 | Phase 8。UAT停止、ESM guard、UAT ALB拒否でもProd継続 |
| TC-004 | 本番p95増加 | PF-001 | 未実施 | 2分warm-up後、同一payload/負荷でdirect/relay各1,000 request以上を計測。p50/p95/p99/平均/throughput/error rateを比較。各側1,000未満は評価不能 |
| TC-005 | UAT遅延p95<=5秒 | PF-002 | 未実施 | Lambda①受信からUAT API受信までを同一Correlation IDで記録。正常負荷の5分窓でsample 100件以上、各窓p95<=5秒。100件未満は評価不能、retry/障害窓と分離 |
| TC-006 | Correlation IDで原因特定 | AV-002/FR-011 | 未実施 | relay internal、mask、SQS enqueue、SQS receive、Lambda② handler、UAT network、UAT app/DB、intentional stop、failover directを個別誘発し、errorType/CloudTrail/queue/DB/ingressPathの証跡で原因を1つに分類 |
| TC-007 | 同一resource順序と処理期限 | FR-006/PF-003/QA-001 | 未実施 | Lambda① timeout 7秒/lease 15秒、Lambda② timeout 30秒/lease 35秒、Main visibility 180秒を照合。完了順逆転、SendMessage結果不明、sequence gap、DLQ guardを試し順序維持またはfail-closedを確認 |
| TC-008 | 重複冪等性 | AV-004/QA-001 | 未実施 | DB transaction内の同一Idempotency-Key retry、処理後response loss、5分超再送、60日保持を確認。業務効果1回、in-place HMAC key rotationなし |
| TC-009 | transient retry | FR-007/AV-005 | 未実施 | Lambda② timeout 30秒、Main visibility 180秒、redrive `maxReceiveCount=5`（初回込み）を照合。408/425/429/500/502/503/504/送信前timeout/処理後response lossを分ける。同じkey/bodyで最大4 HTTP試行、枯渇後unknownをfailure queueへ隔離。501/505等は再試行せず、SQS受信回数とHTTP試行を別計数 |
| TC-010 | permanent隔離 | FR-007/AV-005 | 未実施 | failure queue |
| TC-011 | DLQアラート | FR-011/OP-001 | 未実施 | CloudWatch/SNS |
| TC-012 | UAT負荷制御 | FR-006/FR-007/PF-004 | 未実施 | queue age/concurrency |
| TC-013 | PII masking | SE-001 | 未実施 | Authorizationと非秘密の合成credential markerがSQS本文/属性、DLQ、failure envelope、ログにないことを確認。phoneは`m_[a-z2-7]{26}`（prefix込み28文字）、決定的で128 HMAC bitを保持。値や実Secretを証跡へ保存しない |
| TC-014 | masking/AppConfig failure分離 | FR-005/AV-003/SE-001/OP-003 | 未実施 | Prod継続、SQS送信ゼロ、last-known-goodを実行に使わない |
| TC-015 | auth credential分離 | SE-002 | 未実施 | Lambda①〜⑤のRoleとProd/UAT Secretを分離し、Lambda④のlease-signing key参照とLambda⑤の業務Secret/ALB権限なしを確認。Prod Bearerはvalidator overlap→Service A task置換→Relay/direct確認→旧verifier失効の順でrotation |
| TC-016 | 機密ログ防止 | SE-003 | 未実施 | API Gateway Access/Execution、Lambda、Service B、relay/direct ALBの全log sink。allowlist外のPII path/query、Authorization、bodyが記録されない |
| TC-017 | 重要度別アラート | FR-011/OP-001 | 未実施 | 空queue（N=0）は常にETA=0。非空でμ<=λは∞、非空でμ>λはN/(μ-λ)。Main/DLQ/failureごとにarrivalとterminal ACKを分離 |
| TC-018 | deploy rollback | OP-002 | 未実施 | ECS/Lambda alias |
| TC-019 | mirroring停止 | FR-005/OP-003 | 未実施 | AppConfig/ESM |
| TC-020 | mirroring再開 | FR-005/OP-003 | 未実施 | queue retention |
| TC-021 | 移行/切戻し | MG-001 | 未実施 | no downtime目標 |
| TC-022 | cost/delete | CO-001 | 未実施 | 1h/1d/8h/720h費用、ALB基本費とLCU枠、PrivateLink processing、NAT standard data transfer未価格化、削除後残存費を照合 |
| TC-023 | UAT CRUD業務結果 | QA-001 | 未実施 | CRUD登録/更新/削除、PostgreSQL transaction rollback、外部副作用なしを業務データで確認 |
| TC-024 | Service A不変 | CT-001 | 未実施 | freeze manifestのsource treeとMarkdown/OpenAPI両契約digestをCIで照合。許可済み接続先設定以外のsource差分を検知 |
| TC-025 | API互換性 | FR-003/QA-001 | 未実施 | Prod公開schemaはUUIDv4限定。UAT opaque ID/phoneは内部schemaと有効lease時だけ受理。required-header/invalid IDの400、403/default、body/path不一致422を検証 |
| TC-026 | 未変更failoverと復旧安定化 | FR-010/AV-001/CT-001 | 未実施 | Relay障害後のdirect保護API成功を測りfailover RTOを記録。Primary成功probeが300秒連続するまでfailback metricがUnhealthyのまま維持され、間欠失敗で安定期間が再開することを確認 |
| TC-027 | failover auth互換性 | SE-002 | 未実施 | TLS/Bearerを保護された非破壊APIで確認。valid token成功、synthetic invalid tokenはRelay/direct双方で401/403。公開/healthは認証確認に使わない |
| TC-028 | Fault Injectionの本番隔離 | FR-012 | 未実施 | 専用検証アカウント、allowlist/SCP/IAM Deny/CloudTrail。未認証、期限切れ、対象外ARNの各起動要求が拒否され、event/変更が発生しないことを確認 |
| TC-029 | failure queue手動再送 | FR-008/PF-003 | 未実施 | 未完了sequenceはLambda④専用Roleで再送。COMPLETEは業務結果照合後`RESOLVED_NO_REPLAY`とし再送しない。後続あり/不明は拒否。Lambda④にSQS/ESM権限なし |
| TC-030 | SQS payload上限 | FR-006/FR-013 | 未実施 | AWS SDKのSendMessage入力単位でUTF-8 JSON本文、属性名、型、値を測定し、合計512KiB以下のみ許可。512KiB+1はSQS送信0回・サイズ超過のサニタイズ済み記録・Prod応答維持を確認。SQS 1MiBを超えない |
| TC-031 | 本番/UAT同一イメージ昇格 | FR-002/OP-002 | 未実施 | ECR image digestと両ECS task definitionのdigest一致、環境設定・Secret分離を確認し、digest・実行時刻・証跡を記録 |
| TC-032 | PII pre-send leak detectorと緊急遮断 | FR-005/SE-001/OP-001/OP-003 | 未実施 | synthetic sentinelをmasked envelopeに残す故障を注入し、SendMessageなし、値を含まない`PiiLeakDetected`、Global latch open、以後のLambda① enqueue拒否、queue policy/UAT ingressの二次遮断を確認 |
| TC-033 | 緊急latch read障害のfail-closed | AV-003/SE-001 | 未実施 | DynamoDB Global latch readをtimeout/denyし、Prod応答は継続、SQS登録/UAT転送は0件、原因metric/logにSecret/PIIがないことを確認 |
| TC-034 | Failover health-checker自身の障害 | FR-009/FR-011/AV-001/OP-001 | 未実施 | Lambda③ health probeとLambda⑤ DLQ guardを分離。Scheduler precision60秒、Lambda async event age60秒、scheduledTime stale cutoff150秒、probe RC=2/timeout20/OnFailure、DLQ ESM max2・function RC4・timeout90・visibility>=540、DynamoDB lock競合時の未ACKを検証。全テスト未実施を維持 |
| TC-035 | health-checker障害時の承認DNS fallback | FR-010/AV-001/SE-002/OP-002 | 未実施 | CDK outputに固定されたProd ALB DNSName/HostedZoneIdだけを使う。改ざんtargetはRoute 53呼出し前に拒否し、Alias pairをatomic変更/復元、INSYNC、認証付きAPI、approval/CloudTrailを確認 |

## 記録フォーマット

各テスト実施時は、前提条件、実行コマンド、時刻、期待結果、実結果、Pass/Fail/未実施、証跡、発見課題、改善案、対応要件IDを追記する。個人情報・Secret・生bodyは証跡へ保存しない。
