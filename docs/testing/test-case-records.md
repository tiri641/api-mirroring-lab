# 個別受入テスト記録テンプレート

Phase 0では全件を「未実施」とする。Phase 8以降、各行の空欄を実行前に前提・手順・期待結果で埋め、実行後に実結果・証跡・課題・改善案を追記する。Secret、個人情報、生bodyは証跡へ保存しない。

| ID | 対応要件 | 前提条件 | テスト手順 | 期待結果 | 実際の結果 | 状態 | 証跡 | 課題/改善案 |
|---|---|---|---|---|---|---|---|---|
| TC-001 | FR-004/006 | Phase 4環境 | Service AからCRUDを送信 | Prod応答、UAT業務結果が成立 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-002 | AV-001 | HA profile、承認済み障害試験 | Relayを停止しDNS/RTOを測定 | 目標60秒、最大300秒を記録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-003 | AV-003 | UAT停止可能な環境 | UAT API/ECS/RDSを停止してProdを呼ぶ | Prod連携継続、UATだけ隔離 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-004 | PF-001 | direct baselineと同一負荷 | direct/relayのp50/p95/p99等を比較 | p95増加とエラー率を判定 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-005 | PF-002 | UAT正常、低流量 | Correlation IDの受信時刻を比較 | 通常p95が5秒以内 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-006 | AV-002 | Logs/SQS/DB/DLQ参照権限 | 失敗種別を発生させCorrelation IDで追跡 | 原因を一意に分類 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-007 | PF-003 | sequence route、同一Group | poison message→後続→先行再送 | blocked中は後続をUATへ送らず、解除後に順序再開 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-008 | AV-004 | UAT DB、同一Idempotency-Key | 同一/異なるhashを再送、key rotationを跨ぐ | 同一hashの業務効果は1回、異なるhashは409 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-009 | AV-005 | UAT fault injection | 408/425/429/5xx/timeoutを発生 | 最大4 HTTP試行、SQS再配信で乗算しない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-010 | AV-005 | failure queue | 400/認証/非対応応答を発生 | 不要retryなしでfailure queueへ隔離 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-011 | OP-001 | SNS/Alarm | DLQへ1件投入 | Warning以上の通知とRunbook遷移 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-012 | PF-004 | ESM concurrency設定 | UAT処理能力を下げqueueを蓄積 | concurrency制御、破棄なし、age監視 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-013 | SE-001 | synthetic PII fixture | body/path/query/headerをマスク | SQS/DLQ/ログに原文なし、決定性あり | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-014 | FR-005/SE-001/AV-003 | AppConfig/mask fault | 取得/署名/schema/maskを失敗 | Prod継続、SQS登録なし、LKG不使用 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-015 | SE-002 | Secrets分離 | Prod/UAT tokenとRoleを相互検査 | cross-environment read不可 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-016 | SE-003 | 全log sink、direct ALB | PII/token/bodyを含む入力を送信 | 機密値がログ/ALB access logに残らない | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-017 | OP-001 | Alarm matrix | Critical/Warning/Info条件を発生 | 重要度、継続時間、ownerが正しい | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-018 | OP-002 | UAT/Prod deploy role | ECS/Lambda新versionを異常化 | Circuit Breaker/Alias rollback | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-019 | OP-003 | AppConfig/ESM | enqueueとforwardを個別停止 | 指定状態へ遷移しACK欠損なし | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-020 | OP-003 | queue age/DLQ確認 | 停止後に段階再開 | flag→伝播→ESM、低流量確認 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-021 | MG-001 | freeze manifest | DNSをrelayへ切替/切戻し | Service A変更なし、計画停止0分目標を記録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-022 | CO-001 | AutoDeleteAfterタグ | AWS起動・削除・翌日確認 | 料金、snapshot、残存課金を記録 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-023 | QA-001 | Prod/UAT DB独立 | CRUD/transaction/副作用を検証 | UAT結果、冪等性、外部副作用なし | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-024 | CT-001 | freeze manifest | PR/commitのService A差分を検査 | 許可済み接続設定以外はfail | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-025 | FR-003/QA-001 | 共通契約 | method/path/schema/status/authを比較 | Prod/UATとRelayが互換 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-026 | AV-001/CT-001 | Primary/Secondary | Relayを不健全化しdirect ALBへ接続 | Service A無変更でProd応答 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-027 | SE-002 | TLS/Bearer契約 | Failover経路で認証付きAPI | 証明書、Bearer、scopeが互換 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-028 | FR-012 | 専用検証AWSアカウント | Fault Injection主体/期限/ARNを検査 | Prod操作はSCP/IAMで拒否 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-029 | FR-008/PF-003 | failure queue/blocked state | 承認付き再送を最大回数まで実行 | 最大3回、解除監査、UAT結果確認 | 未実施 | 未実施 | 未取得 | 未記録 |
| TC-030 | FR-006/FR-013/SE-001 | payload boundary fixture | 512KiB、512KiB+1、1MiB境界を送信 | 512KiB以下のみSQS登録 | 未実施 | 未実施 | 未取得 | 未記録 |
