# 個別受入テスト記録テンプレート

Phase 0では全件を「未実施」とする。Phase 8以降、各行の空欄を実行前に前提・手順・期待結果で埋め、実行後に実結果・証跡・課題・改善案を追記する。Secret、個人情報、生bodyは証跡へ保存しない。

| ID | 対応要件 | 前提条件 | テスト手順 | 期待結果 | 実際の結果 | 状態 | 証跡 | 課題/改善案 |
|---|---|---|---|---|---|---|---|---|
| TC-001 | FR-001/FR-004/FR-006/CT-001 | Phase 1 direct環境、Phase 4 relay環境 | Phase 1でService Aからdirect CRUDを確認しfreeze manifest/digestを記録。Phase 4では同一Service A artifactのdigestを照合してrelay CRUDを送信 | directとrelay両方でProd応答、UAT業務結果が成立し、Phase 1 freeze後のService A source hashが不変 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-002 | AV-001 | Labではhealth-checker・共通VPCE・DNS Resolverが稼働、合成ユーザーfixture、Service Aと同じBearer、UUID v4 X-Request-ID、承認済みRelay障害試験 | Relay Lambda/API統合障害を注入し、新規TCPで保護された`GET /users/{syntheticId}`を呼び、DNS/RTOを測定。`/health`は認証不要のため認証互換性判定に使わない。response body/ID/tokenを破棄しログ・証跡へ残さない。共通AZ全停止は対象外 | 目標60秒、最大300秒を実測し、障害注入時刻、DNS回答、TCP、認証API成功時刻を記録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-003 | AV-003 | UAT停止可能な環境 | UAT API/ECS/RDSを停止してProdを呼ぶ | Prod連携継続、UATだけ隔離 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-004 | PF-001 | direct baselineと同一payload/負荷、負荷生成器、warm-up 2分 | direct/relay各1,000 request以上を計測しp50/p95/p99/平均/throughput/error rateを比較 | baseline差分とp95増加<=300msを判定。各側1,000未満は合否でなく評価不能 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-005 | PF-002 | UAT正常、同一route、CloudWatch/Service B受信時刻を参照可能 | 正常負荷5分窓でCorrelation IDごとのLambda①受信時刻とUAT API受信時刻を比較 | 100 sample以上の各窓でp95<=5秒。100未満は評価不能。retry/障害窓を除外し別記録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-006 | AV-002 | Logs/SQS/DDB/DB/DLQ/CloudTrail参照権限、Service A stable X-Request-ID | relay internal、mask、SQS enqueue、SQS receive、Lambda②、UAT network、UAT app/DB、intentional stop、failover directを個別に発生させ、同じCorrelation IDを追跡 | 各ケースをerrorType・CloudTrail・queue/failure record・DB outcome・ingressPathの証跡で一意に分類。件数だけで推定しない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-007 | PF-003 | sequence route、同一Group | Lambda①完了順を逆転、SendMessage結果不明/台帳更新失敗、sequence gap、同一key retry、DLQ guardを発生 | ENQUEUED/COMPLETE台帳とUAT version順の副作用のみ許可し、確定不能時はfail-closed | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-008 | AV-004 | UAT DB、同一Idempotency-Key | 同一/異なるhashを再送し、5分超と60日保持境界を確認 | 同一hashは保存済みstatus/ETagと`Idempotency-Replayed: true`、業務効果1回。異なるhashは409。in-place key rotationなし | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-009 | AV-005 | UAT fault injection | 408/425/429/500/502/503/504/timeoutを発生 | 最大4 HTTP試行、その他の5xxは隔離、SQS再配信で乗算しない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-010 | AV-005 | failure queue | 400/認証/非対応応答を発生 | 不要retryなしでfailure queueへ隔離 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-011 | OP-001 | SNS/Alarm | DLQへ1件投入 | Warning以上の通知とRunbook遷移 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-012 | PF-004 | ESM concurrency設定 | UAT処理能力を下げqueueを蓄積 | concurrency制御、破棄なし、age監視 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-013 | SE-001 | synthetic PII fixture | body/path/query/headerをマスクし、同一IDをpath/bodyに置く | SQS/DLQ/ログに原文なし、routeをまたいで同じsemantic field IDの変換が一致、各opaque値は少なくとも128bit、決定性あり | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-014 | FR-005/SE-001/AV-003 | AppConfig/mask fault | 取得/署名/schema/maskを失敗 | Prod継続、SQS登録なし、LKG不使用 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-015 | SE-002 | Secrets分離、Lambda①〜④の各execution role | Prod/UAT tokenとRole、Lambda④ policyを検査 | cross-environment read不可。Lambda④はUAT secret/対象DDB/HTTPSに限定され、main/DLQ/failure queue権限とESM操作権限を持たない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-016 | SE-003 | 全log sink、direct ALB | PII/token/bodyを含む入力を送信 | 機密値がログ/ALB access logに残らない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-017 | OP-001 | Alarm matrix、各queueの到着率・終端ACK率・depth | Critical/Warning/Info条件と`arrival rate >= terminal ACK rate`を発生 | 重要度、継続時間、ownerが正しい。各queueのETAは`N/(μ-λ)`、`μ<=λ`は無限大、depthゼロは0と表示し、Main/DLQ/failure間でrateを混算しない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-018 | OP-002 | UAT/Prod deploy role | ECS/Lambda新versionを異常化 | Circuit Breaker/Alias rollback | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-019 | OP-003 | AppConfig/ESM | enqueueとforwardを個別停止 | 指定状態へ遷移しACK欠損なし | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-020 | OP-003 | queue age/DLQ確認 | 停止後に段階再開 | flag→伝播→ESM、低流量確認 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-021 | MG-001 | freeze manifest | DNSをrelayへ切替/切戻し | Service A変更なし、計画停止0分目標を記録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-022 | CO-001 | AutoDeleteAfterタグ、Cost estimateの仮定 | AWS起動・削除・翌日確認し、NAT比較を含む費目を照合 | 料金、snapshot、残存課金を記録。NAT standard data transferが未価格化で小計外と明示され、未確定転送量を総額として扱わない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-023 | QA-001 | Prod/UAT DB独立 | CRUD/transaction/副作用を検証 | UAT結果、冪等性、外部副作用なし | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-024 | CT-001 | freeze manifest | PR/commitのService A差分を検査 | 許可済み接続設定以外はfail | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-025 | FR-003/QA-001 | 共通OpenAPI契約、Prod/UAT、Relay | method/path/schema/status/authを比較し、UUID v4境界、UAT lease付きopaque ID、PUT body.id/path id一致、不一致、403とserver errorを確認 | Prod/UATとRelayが互換。ProdのID/headerはUUID v4限定、UAT opaque IDは有効lease時のみ、body/path不一致は422、403/default server responseを契約どおり返す | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-026 | AV-001/CT-001 | Primary/Secondary、合成ユーザーfixture、Service Aと同じBearer、UUID v4 X-Request-ID | Relayを不健全化し、新規TCPでdirect ALBへ保護された`GET /users/{syntheticId}`を送信。body/ID/tokenを破棄しログへ残さない | Service A無変更でProd応答。公開`/health`だけの成功を認証互換性の合格にしない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-027 | SE-002 | TLS/Bearer契約、合成ユーザーfixture、Service Aと同じBearer、UUID v4 X-Request-ID | Failover経路で保護された非破壊user GETを実行 | 証明書、Bearer、scopeが互換。response body/ID/tokenを保存しない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-028 | FR-012 | 専用検証AWSアカウント | Fault Injection主体/期限/ARNを検査 | Prod操作はSCP/IAMで拒否 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-029 | FR-008/PF-003 | failure queue/blocked state、UAT version、sequence ledger、ESM/in-flight状態 | 通常の未完了sequence、後続sequenceあり/不明、UAT成功後・元SQS ACK前クラッシュでsequence COMPLETEの3経路を判定。operator Invoke先とLambda④ IAMも確認 | 未完了かつ安全条件のみ独立Role Lambda④で再送。COMPLETEはUAT結果/版数を照合して`RESOLVED_NO_REPLAY`へ監査記録し、UAT再呼出しなしで解除。後続あり/不明は拒否。Lambda④にSQS/ESM権限なし | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-030 | FR-006/FR-013/SE-001 | payload boundary fixture | 512KiB、512KiB+1、1MiB境界を送信 | 512KiB以下のみSQS登録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-031 | FR-002/OP-002 | UAT検証済みの同一ECR image digest、両環境のtask definition/設定参照権限 | UATからProdへ昇格しECR digestと両task definitionを照合、環境設定・Secret ARNが分離していることを確認 | 両環境が同一digestで稼働し、設定・認証情報は環境別。digestと実行結果の証跡を記録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-032 | SE-001/OP-001/OP-003 | synthetic sentinel、send-call/queue/audit参照、approved fault injection | mask outputへsentinelが残るケースを注入し、送信前Verifierを通す | SQS SendMessageなし、値を含まないPiiLeakDetected metric、Global latch open、後続enqueue停止、queue policy/UAT ingress二次遮断を記録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-033 | SE-001/AV-003 | DynamoDB fault injection、Service A/Prod/SQS証跡 | Global latch strong Getをtimeout/denyし、Service A mutationを実行 | Prod business response継続、SQS登録/UAT転送ゼロ、fail-closed cause記録、secret/PIIなし | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-034 | AV-001/OP-001 | Scheduler、Lambda③ ReservedConcurrency=3、guard ESM MaximumConcurrency=1、health-check failure queue、Route 53 health stateの観測権限 | Scheduler delivery error、Lambda③ handler failure、90秒遅延probeが重なる間のDLQ guard起動を個別/並行で発生させ、failure queue/heartbeat alarm/health metric/DNSを記録 | guardと最大2 probeの同時実行でprobe metricを更新可能。ReservedConcurrency=3で追加throttle/欠測がないか観測する。古いprobeを再実行しない。Critical通知とoperator手順、両metric欠測時の限界を確認 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-035 | AV-001/SE-002/OP-002 | Prod API正常、synthetic user fixture、Service Aと同じBearer、UUID v4 X-Request-ID、Route 53/DNS/CloudTrail参照権限、二者承認済み`dns-override` workflowとIAM条件 | health-checker control pathを停止しDNS回答が不適切なケースで、Failover Alias pairをProd ALB Simple Aliasへ一括置換。新規TCPで保護されたuser GETを確認後、health path復旧に合わせIaC pairへ一括復元。body/ID/tokenは保存しない | ProdへのBearer付き非破壊APIが成功し、対象zone/name/type/action以外を変更できず、変更状態がINSYNC後にDNS/HTTPが期待どおりとなる。approval・CloudTrail・change IDを記録し、Service A sourceは不変 | 未実施 | 未実施 | 未取得 | 未記録 |

実施時は各TCの証跡欄または添付記録へ、実行コマンドと実行時刻（UTC）を必ず追記する。
