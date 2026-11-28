# リトライ・監視・運用メトリクス設計

## 1. エラー分類

| 分類 | 例 | Lambda②の動作 |
|---|---|---|
| Permanent | 400, 401, 403, 404, schema/auth failure | failure queueへ隔離し、元メッセージは成功ACK |
| Transient | 429, 500, 502, 503, 504, network timeout | 初回含む4 HTTP試行、指数backoff+jitter |
| Unknown | DNS/TLS/接続断、非標準応答 | 安全側でtransient、4試行後にfailure queue。結果不明はACKしない |
| Duplicate | UAT DBの既存Idempotency Key | business effectなしで成功ACK、Info metric |

HTTP試行回数とSQS ApproximateReceiveCountは別フィールドで記録する。Lambda②内で4回試行後、failure queueへのSendMessageが確認できたときだけ元メッセージをACKする。failure queue送信が不明/失敗なら例外を返し、元メッセージをSQS/DLQ側へ残す。

backoffは例として100ms、200ms、400msにjitterを加える。UAT API timeout 1秒/5秒/10秒/25秒を試験する。30秒はAPI Gateway同期の設計制約に近いため、非同期側で試験する。

## 2. SQS設定案

- FIFO queue、content based deduplicationは使わず、`MessageDeduplicationId=requestId`を明示。
- MessageGroupIdはマスク済みresource key。
- Batch size 1を初期値にし、順序と失敗境界を明確化。必要なら同一groupを含むbatchのpartial failureをテストする。
- Lambda②の初期timeoutは30秒、UAT HTTPはconnect 1秒/read 5秒、全体deadlineは20秒とする。HTTPは初回を含む4試行、backoff上限を1秒とする。
- Visibility timeoutは180秒（Lambda② timeoutの6倍以上）とし、Message retentionは14日、DLQの`maxReceiveCount`は3とする。受信回数だけでHTTP最大試行回数を判断しない。
- MaximumConcurrencyとReservedConcurrencyでUATを保護する。RPSの厳密な上限ではないため、UAT処理時間とqueue ageを併せて調整する。
- `uat-mirror.fifo`、`uat-mirror-failure.fifo`、`uat-mirror-dlq.fifo`の名称・責務・ACK条件は[SQSメッセージ仕様](sqs-message.md)で固定する。失敗メッセージqueueは、永久失敗・retry exhaustedを手動再送用に保存し、SQS redriveのDLQは想定外handler失敗を隔離する。

## 3. ログ

JSON fields: `timestamp`, `level`, `correlationId`, `requestId`, `stage`, `environment`, `method`, `routeTemplate`, `statusCode`, `durationMs`, `retryCount`, `sqsReceiveCount`, `errorType`, `maskingPolicyVersion`。

出力禁止: 生body、response body、Authorization、Cookie、DB password、HMAC key、PIIを含むURL/ID。Correlation IDはログだけに使い、CloudWatch metric dimensionには使わない。ログ保持はハンズオン7日、運用想定30日。

## 4. メトリクス/アラーム

Namespace `ApiMirroring`、dimensionは`Environment`, `Route`, `ErrorType`など低カーディナリティに限定する。

| 重要度 | 条件 | 初期アラーム案 |
|---|---|---|
| Critical | Prod API連携停止、failover失敗、PII漏えい | 1〜2 datapoints、欠測はbreaching、SNS即時 |
| Warning | p95劣化、DLQ>=1、failure queue>=1、queue age>=60s、mask失敗、throttle | 5分継続。p95はSampleCount>=10、サンプル不足はNoDataとして別通知 |
| Info | failover/failback、retry成功、重複、mirror停止/再開 | Dashboard/通知は抑制可能 |

監視対象はAPI Gateway 5XX/Latency/IntegrationLatency、Lambda Errors/Duration/Throttles/Concurrency、ALB HealthyHostCount/target 5XX/response time、RDS CPU/Connections/FreeableMemory/FreeStorage、SQS visible/not-visible/oldest age、failure queue、DLQ、UAT success/failure/latency/retry/duplicate、`prodAccepted - sqsSent`差分である。failure queue/DLQの保持期限接近もWarningとする。

## 5. CloudWatch Logs Insights例

```text
fields @timestamp, level, stage, environment, routeTemplate, errorType, durationMs
| filter correlationId = "<検証時に指定したID>"
| sort @timestamp asc
```

本文検索を前提にしない。Correlation IDごとの欠損判定は、Relay accepted、SQS sent、UAT received、UAT outcomeのイベント集合で行う。
