# リトライ・監視・運用メトリクス設計

## 1. エラー分類

| 分類 | 例 | Lambda②の動作 |
|---|---|---|
| Permanent | 400, 401, 403, 404, schema/auth failure | failure queueへ隔離し、元メッセージは成功ACK |
| Transient | 429, 500, 502, 503, 504, network timeout | 初回含む最大4 HTTP試行、指数backoff+jitter。SQS再配信は試行数を増やさない |
| Unknown | DNS/接続断、非標準応答 | 安全側でtransient、4試行後に`failureType=unknown`としてfailure queueへ隔離。failure queue送信確認後だけACKし、UAT業務結果不明としてmanual replayを要求 |
| Duplicate | UAT DBの既存Idempotency Key | business effectなしで成功ACK、Info metric |

status、retry可否、最大HTTP試行、ACK先、failureTypeを次の表で固定する。`5xx`は再試行対象を明示した4種類だけとし、501/505を含むその他の5xxはPermanentとする。

| HTTP/結果 | Retry | 最大HTTP試行 | ACK/保全先 | failureType |
|---|---:|---:|---|---|
| 2xx | No | 1 | 成功ACK | `success` |
| 3xx | No（redirect追随なし） | 1 | failure queue後ACK | `redirect` |
| 400/401/403/404/412/415/422 | No | 1 | failure queue後ACK | `permanentHttp` |
| 408/425/429/500/502/503/504 | Yes | 4 | 成功ACKまたはexhaust後failure queue | `transientHttp` |
| 409（同一key・同一hash） | No | 1 | DuplicateとしてACK | `duplicate` |
| 409（hash不一致） | No | 1 | failure queue後ACK | `idempotencyConflict` |
| その他4xx/5xx（501/505を含む） | No | 1 | failure queue後ACK | `unsupportedHttp` |
| TLS/hostname/schema/config failure | No | 1 | failure queue後ACK | `securityOrConfig` |
| DNS/接続断、非標準応答 | Yes（safe transient） | 4 | unknown failure queue後ACK | `unknown` |

TLS証明書検証失敗、hostname不一致、schema/config失敗はTransient retryせず隔離する。AWS SDKの内部retryは`maxAttempts=1`に固定し、HTTP retry・SQS receive・manual replayを別カウンタで記録する。

HTTP試行回数、SQS ApproximateReceiveCount、manual replay countは別フィールドで記録する。Lambda②内で4回試行後、failure queueへのSendMessageが確認できたときだけ元メッセージをACKする。Unknownも同じ境界で、failure queue送信成功後はACKして再実行を止めるが、`unknown`として業務結果の再確認を必須にする。順序保証routeでfailureを確定した場合は、先に`MirrorGroupBlocks`へ条件付き保存し、保存とfailure queue送信の双方が確認できたときだけACKする。blocked中の後続はUATへ送らず、`blockedGroup`としてfailure queueへ保全する。failure queue送信またはblock状態保存が不明/失敗なら例外を返し、元メッセージをSQS/DLQ側へ残す。

backoffは例として100ms、200ms、400msにjitterを加える。UAT APIのconnect timeoutは1秒、read timeoutは5秒、Lambda②のoverall deadlineは27秒、failure queue送信timeoutは1秒、Lambda② timeoutは30秒とする。4回の試行、backoff、failure queue送信を合計27秒以内に収め、残り時間がない場合は新しいHTTP試行を開始しない。UAT API timeout 1秒/5秒/10秒/25秒を試験する。30秒はAPI Gateway同期の設計制約に近いため、非同期側で試験する。

## 2. SQS設定案

- FIFO queue、content based deduplicationは使わず、`MessageDeduplicationId=requestId`を明示。手動再送時は再送ごとの新しいdeduplication IDを使い、元のrequestId/idempotencyKeyを監査属性へ残す。
- MessageGroupIdはマスク済みresource key。
- Batch size 1を初期値にし、順序と失敗境界を明確化。必要なら同一groupを含むbatchのpartial failureをテストする。
- Lambda②のtimeoutは30秒、UAT HTTPはconnect 1秒/read 5秒、全体deadlineは27秒とする。HTTPは初回を含む最大4試行、backoff上限を1秒とし、failure queue送信を含めてdeadlineを超えない。
- SQSのVisibility timeoutは180秒（Lambda② timeoutの6倍以上）、Message retentionは14日、予期しないhandler失敗のredrive `maxReceiveCount`は2とする。これはHTTP retryではなく、stale lease guardがESMを止めるまで同一FIFO Groupの後続をロックする保護再受信である。業務的なHTTP retryはLambda②内の4試行だけに限定し、SQS再配信による試行の乗算を防ぐ。Lambda②はUAT I/O前にGroup processing leaseを取得し、timeout/error時は15秒周期のLambda③ stale lease guardがGSIをQueryして45秒lease超過をblocked化し、対象ESMを30秒以内にDisabledにする。guardは`groupId + leaseId + fenceToken`の条件付き更新で重複実行を安全に無視する。SQS受信回数とHTTP試行回数は別々に記録する。
- MaximumConcurrencyとReservedConcurrencyでUATを保護する。RPSの厳密な上限ではないため、UAT処理時間とqueue ageを併せて調整する。
- `uat-mirror.fifo`、`uat-mirror-failure.fifo`、`uat-mirror-dlq.fifo`の名称・責務・ACK条件は[SQSメッセージ仕様](sqs-message.md)で固定する。失敗メッセージqueueは、永久失敗・retry exhaustedを手動再送用に保存し、SQS redriveのDLQは想定外handler失敗を隔離する。メインqueueの最古メッセージが保持期間の80%（11.2日）を超えたらWarning、90%（12.6日）またはdrain ETAが残存期間を超えたらCriticalとし、保全・再送・承認のRunbookへ遷移する。

## 3. ログ

JSON fields: `timestamp`, `level`, `correlationId`, `requestId`, `stage`, `environment`, `method`, `routeTemplate`, `statusCode`, `durationMs`, `retryCount`, `sqsReceiveCount`, `errorType`, `maskingPolicyVersion`。

出力禁止: 生body、response body、Authorization、Cookie、DB password、HMAC key、PIIを含むURL/ID。Correlation IDはログだけに使い、CloudWatch metric dimensionには使わない。ログ保持はハンズオン7日、運用想定30日。

## 4. メトリクス/アラーム

Namespace `ApiMirroring`、dimensionは`Environment`, `Route`, `ErrorType`など低カーディナリティに限定する。

| 重要度 | 条件 | 初期アラーム案 |
|---|---|---|
| Critical | Prod API連携停止、failover失敗、PII漏えい、メインqueue保持期限リスク | 1〜2 datapoints、欠測はbreaching、SNS即時。`prodAccepted-sqsSent`は5分間連続かつ100件以上、または比率1%超をCritical候補とする |
| Warning | p95劣化、DLQ>=1、failure queue>=1、queue age>=60s、mask失敗、throttle | 5分継続。p95はSampleCount>=10、サンプル不足はNoDataとして別通知 |
| Info | failover/failback、retry成功、重複、mirror停止/再開 | Dashboard/通知は抑制可能 |

監視対象はAPI Gateway 5XX/Latency/IntegrationLatency、Lambda Errors/Duration/Throttles/Concurrency、ALB HealthyHostCount/target 5XX/response time、RDS CPU/Connections/FreeableMemory/FreeStorage、SQS visible/not-visible/oldest age、failure queue、DLQ、UAT success/failure/latency/retry/duplicate、`prodAccepted - sqsSent`差分、blocked Group数/最古blocked時刻/blocked継続時間である。custom metricはEMF Logsから生成し、standard resolution、最大30 series、Logs Insights検索1GiB/月、Dashboard 1個を初期見積条件とする。メインqueue、failure queue、DLQの3キューすべてで、`ApproximateNumberOfMessagesVisible > 0`を条件に保持期限80%をWarning、90%またはdrain ETAが残り保持時間を超える場合をCriticalとする。Age alarmはEvaluationPeriods=3、DatapointsToAlarm=2、TreatMissingData=notBreachingとし、visible message alarmとのComposite Alarmで空queueの誤報を防ぐ。UAT連携p95は5分窓、EvaluationPeriods=3、DatapointsToAlarm=2、SampleCount<10はNoDataとして通知しない。drain ETAの`effectiveDrainRate`は過去15分のmain queueからの成功ACK数とfailure queue送信成功ACK数の合計を分/換算した値とし、`(visibleMessageCount + notVisibleMessageCount) / effectiveDrainRate`で計算する。ESM Disabled、実効Concurrency=0、またはeffectiveDrainRate=0ならinfiniteとし、remaining retentionを超えた場合をCriticalにする。blocked Groupは`blockedGroupCount >= 1`を1分窓2/2でWarning、5件以上または最古blockedが5分超でCritical、owner=platform-oncallへ通知する。Critical時は新規enqueue停止、ESM停止、queue保全、owner通知、manual replay承認へ遷移する。`queueName`を低カーディナリティdimensionにし、SQS送信のhard deadline超過、ESM/flag不一致、AppConfig invalidも監視する。AppConfig invalidはLambda②が1秒以内に対象ESMのUpdateEventSourceMappingを2回まで試行し、30秒以内にDisabledを確認する。確認できない場合はLambda③ guardへEventBridge通知し、guard失敗またはESMがEnabledのままならCriticalとしてUAT ALB拒否を適用する。各Critical alarmには`owner=platform-oncall`、15分ack、30分escalation、Runbook actionを紐付ける。failure recordは`sourceMessageId`/`requestId`から決定する`failureRecordId`を持ち、DynamoDBの`failureDeliveryState=pending|sent`を条件付き更新する。同じIDでfailure queue送信を再試行し、`sent`確認後だけ元メッセージをACKする。

## 5. CloudWatch Logs Insights例

```text
fields @timestamp, level, stage, environment, routeTemplate, errorType, durationMs
| filter correlationId = "<検証時に指定したID>"
| sort @timestamp asc
```

本文検索を前提にしない。Correlation IDごとの欠損判定は、Relay accepted、SQS sent、UAT received、UAT outcomeのイベント集合で行う。
