# リトライ・監視・運用メトリクス設計

## 1. HTTP再試行と隔離

| HTTP/結果 | Retry | HTTP試行上限（初回込み） | 終端処理 | failureType |
|---|---:|---:|---|---|
| 2xx | なし | 1 | status/version検証後にsequence COMPLETE、元messageを成功ACK | `success` |
| 2xx + `Idempotency-Replayed: true` | なし | 1 | 同一hash/status/ETag versionを検証してCOMPLETE、ACK | `duplicate` |
| 3xx | なし | 1 | redirect追随せずfailure queueへ隔離後ACK | `redirect` |
| 400/401/403/404/412/415/422 | なし | 1 | failure queueへ隔離後ACK | `permanentHttp` |
| 408/425/429/500/502/503/504 | あり | 論理リクエスト全体で最大4 | 成功ACK、または枯渇後failure queueへ隔離してACK | `transientHttp` |
| 409（同一Idempotency-Keyで異なるrequest hash） | なし | 1 | failure queueへ隔離後ACK、Groupをblock | `idempotencyConflict` |
| その他4xx/5xx（501/505含む） | なし | 1 | failure queueへ隔離後ACK | `unsupportedHttp` |
| TLS/hostname/schema/config failure | なし | 1 | failure queueへ隔離後ACK | `securityOrConfig` |
| DNS/接続断/HTTP結果不明 | あり。同じIdempotency-Key/bodyで論理リクエスト全体最大4 HTTP試行 | 残りの永続枠まで | 同一keyの再試行で成功/`Idempotency-Replayed`を確認。4枠消費後も不明ならunknownとしてfailure queueへ隔離後ACKし、業務結果を手動確認 | `unknown` |

5xxは500/502/503/504だけを再試行する。HTTP試行はsequence recordの`httpAttemptSlotsConsumed`で論理リクエスト全体を数える。Lambda②は各UAT HTTP送信の直前に、processing lease/fencing tokenが有効で`httpAttemptSlotsConsumed < 4`であることを条件にcounterを1増やして永続化する。条件付き更新の成否が不明な場合はHTTPを送らず、次の受信で強整合readする。枠消費後にLambdaが停止してもその枠は戻さないため、実際のHTTP送信数は4以下となる。`httpAttemptSlotsConsumed=4`ならSQS再配信後もUAT HTTPを行わずfailure recordの永続化/送信だけを再試行する。failure record保存が繰り返し失敗した場合もUATへの再試行は増えない。AWS SDK retryは`maxAttempts=1`。HTTP attempt slots、SQS `ApproximateReceiveCount`、operatorのmanual replay attemptは別々に記録する。指数backoff例は100/200/400msにjitter、上限1秒。Lambda②のexecution deadlineは各Lambda invoke開始から27秒であり、SQS再配信後のinvokeは新しいexecution deadlineを持つが、永続HTTP attempt capはリセットしない。UAT connect timeout 1秒、read timeout 5秒、failure queue send timeout 1秒とし、最悪6秒のUAT request、1秒のfailure保存、1秒の応答/cleanup余裕を含む残り8秒未満では新しいHTTPを開始しない。Lambda② timeoutは30秒。HTTP試行、failure保存、ACKのいずれもexecution deadline内に完了しない場合はACKせず、新しいHTTP枠を消費しない。

HTTP結果不明はUATが処理済みの可能性があるため、論理リクエスト全体で消費済み枠が4未満の場合だけ**同じIdempotency-Keyと同じcanonical body**で再試行する。UATはidempotency recordと業務更新を同一DB transactionで確定するため、既処理なら同じstatus/ETagの`Idempotency-Replayed: true`を返し、未処理なら一度だけ処理する。4枠消費後も結果不明なら自動HTTP試行を終了し、failure queueへ隔離してUAT業務結果/versionとidempotency rowを手動照会する。failure record作成に失敗してSQS messageが再配信されても、counterを戻さずUAT HTTPを再実行しない。手動再送も同じIdempotency-Keyを使い、別keyを発行しない。DB transaction commit自体の結果がService B内部で不明な場合は、Service B側でidempotency rowと業務データを照合し、業務更新を独立に再実行しない。

### Failure record状態

`MirrorFailureRecords.failureDeliveryState`を正本とし、`pending -> sent -> sourceAckReady`とする。`pending`はmasked envelope永続化済み、`sent`はfailure queueへのSendMessage成功応答と台帳保存済み、`sourceAckReady`は元SQS messageに成功応答を返せる状態であり、SQSから実削除されたことを意味しない。`failureRecordId`はopaque HMAC requestIdと同じ値で、failure queueの`MessageDeduplicationId`と台帳keyに使う。再受信時は`pending`なら同じIDで再送、`sent`なら再送せず`sourceAckReady`へ進み、`sourceAckReady`なら元messageを成功ACKする。元masked envelopeは332 KiB以下、failure metadataは8 KiB以下、SQS failure message body+全属性は340 KiB以下、DynamoDB全attribute itemは350 KiB以下に制限する（DynamoDB上限400 KB）。送信後・台帳更新前のcrashではfailure queueの重複messageがあり得るため、manual replayは`failureRecordId`の条件付きclaimと永続counterで制御する。SQS FIFOの5分dedup期間はexactly-once保証ではない。

順序保証routeではfailure確定前にGroupを条件付きblockする。`MirrorFailureRecords.manualReplayAttemptsConsumed`は0〜3、`MirrorGroupBlocks.manualReplayRoundsConsumed`も0〜3を永続保持する。Lambda④はHTTP送信前にfailure recordの`manualReplayAttemptsConsumed < 3`とfailureRecordId、sequence、READY状態、処理lease不在を条件に1枠を原子的に消費する。operatorはLambda④ InvokeまたはCOMPLETEの解決処置の前に`manualReplayRoundsConsumed < 3`を条件に同じGroup keyへ`ADD counter=1`し、recoveryId/actor/changeIdを同じUpdateItemで記録する。異なるfailure recordの手動再送でもGroup counterは共有し、予約後crash/timeout/結果不明で枠を戻さない。attemptIdを変えても各上限を迂回できない。4回目のGroup roundはInvoke・Group解除・failure source削除・main ESM再開より前に拒否する。failure recordの保存、failure queue送信、`sourceAckReady`のいずれかが失敗/不明ならsource messageをACKしない。DLQ guardも`BLOCKED_RECORDED`と`sourceAckReady`を確認するまでDLQ sourceをACKしない。

## 2. SQS・Lambda Event Source Mapping

- Main/failure/DLQはFIFO、content-based deduplication無効、batch size 1。Mainの`MessageDeduplicationId`はHMAC済みIdempotency-Key、`MessageGroupId`はHMAC済みresource key。手動再送は新しいopaque deduplication IDを使うが、業務Idempotency-Keyは変えない。
- Main queueのVisibility timeoutは180秒（Lambda② timeout 30秒の6倍）、message retention 14日、redrive `maxReceiveCount=5`（初回を含む最大5回の受信後にDLQへ移動）とする。これはHTTP試行予算とは別のLambda/SQS handler配信保護であり、SQS receive countをHTTP試行数へ加算しない。unexpected handler errorは5回のMain配信でDLQへ移し、Lambda⑤ guardが隔離する。同一論理リクエストのUAT HTTP試行総数は全handler起動を通して最大4であり、各配信はsequence recordの残り枠だけ使う。
- Lambda②は各batchで`MirrorCircuitState(PK=ROUTE53, SK=PRIMARY_RECOVERY)`を強整合readする。`failoverGapGate=OPEN`、state欠落/不正、`lastProbeAt`が150秒より古い、またはread errorならUAT HTTPを行わず、自身の許可済みEvent Source MappingをDisabledにして状態を確認する。disable不成立ならbatchをfailedとして返しCritical通知し、messageをACKしない。すでにUAT HTTPを開始したin-flight requestは完全取消を保証できないため、完了/結果不明を台帳へ残し、failover gate解決前に再開しない。
- Lambda② timeout 30秒、Event Source Mapping `MaximumConcurrency=2`、ReservedConcurrency=2、UAT ECS 1 task、DB pool上限2。これは同時実行数制限であり厳密RPS制限ではない。異なるresource groupだけを並列処理する。
- Lambda③はhealth probe専用。timeout 20秒、ReservedConcurrency=2、1分SchedulerからPrimary/Secondaryを並行probeする。Scheduler delivery retryは0、最大event ageは60秒。Scheduler payloadの`scheduledTime`は`<aws.scheduler.scheduled-time>` context attributeを使って設定し、FlexibleTimeWindowはOFFとする。Lambda非同期設定は`MaximumRetryAttempts=0`、`MaximumEventAgeInSeconds=60`、OnFailure destinationをhealth-checker failure Standard queueへ設定する。Schedulerの配信精度60秒とLambda async queueの最大event age60秒に30秒の余裕を加え、handlerは現在時刻から`scheduledTime`が150秒を超えたeventをstaleとして成功終了しhealth metricを出さない。failure destination/`AsyncEventAge`/`AsyncEventsDropped`を監視する。
- Lambda③は`MirrorCircuitState(PK=ROUTE53, SK=PRIMARY_RECOVERY)`でRelay Primaryの安定状態を永続化する。各有効Scheduler eventのprobe完了時に`lastProbeAt`を条件付き更新し、Primary probe不健全時は最初に`failoverGapGate=OPEN`、単調増加`failoverEpoch`、`openedAt`、`reconciliationStartAt`を条件付き保存する。route-control writeが失敗した場合は独立した`MirrorCircuitState(PK=GLOBAL, SK=CONTROL)`へ`uatForwardingPaused=true`とepoch/reasonを条件付き保存する。続いてMain ESMをDisabledへ更新して状態を確認し、その後Primary metricを0にする。route-control、Global pause、ESM停止のどれかを確認できれば既存送信経路はfail-closedとなる。3つ全てが失敗する複合制御障害でもProd優先でmetric 0を発行してDNS failoverを継続し、Critical `FailoverControlUncertain`を出す。この時はUAT処理継続を排除できず、global pause/gateを自動解除せずProd mutation台帳で全件照合する。`scheduledTime`はDynamoDB条件付き更新で単調増加させ、重複/順不同eventをmetric発行前に無視する。前回から90秒超のschedule gap、成功probe間隔150秒超、state読み書き失敗時はhold-downをリセットする。scheduled timeと実probe時刻の両方が300秒以上経過し、成功probe間隔が途切れていない場合だけPrimary metricを1へ戻す。Primary回復後もgate/pauseは自動解除しない。Lambda①は各requestでGlobal latchとpauseを強整合readし、Lambda②/④は各UAT HTTP直前にGlobal latch/pauseとroute gateを強整合readする。OPEN/true/欠落/不正/read error時はUAT I/Oをせず、Lambda②は自分のMain ESM停止を試みACKしない。`lastProbeAt`が150秒より古い場合もfail-closedにする。Prod Service Bのidempotency rowに保存したCorrelation ID/ingressPath/versionを基準に、`reconciliationStartAt`から全Prod mutationをsequence/SQS/UAT状態と照合する。未転送mutationあり、または完全性不明ならUAT停止を継続する。CLOSEDは二者承認workflowで照合証跡digest、failoverEpoch、未解決0を確認した後だけ許可する。照合行を削除せずgate close後90日保持する。metric欠測時のRoute 53 health checkはUnhealthyとする。5分hold-downはfailback専用である。
- DLQ guardとstale processing lease sweepはLambda⑤へ分離する。Lambda⑤ timeout 90秒、ReservedConcurrency=4、DLQ ESM `MaximumConcurrency=2`。SQS source visibility timeoutは最低540秒（Lambda timeoutの6倍）、retentionは14日。AWSのSQS ScalingConfigでMaximumConcurrencyの最小値は2。Lambda⑤は1分Schedulerのsweep最大2実行とDLQ ESM最大2実行を合わせた最大4枠を確保する。
- Lambda⑤はDynamoDB `MirrorCircuitState(PK=DLQ_GUARD, SK=LOCK)`の条件付きleaseを所有し、owner UUID、単調増加fencing token、120秒lease expiryでDLQ guardとlease sweepのcritical sectionを直列化する。lockがbusy/不明ならDLQ itemはfailedとして返しACKしない。sweepだけは次周期に再試行するためskipを成功終了として記録する。Lambda⑤の90秒上限に対しleaseは120秒、SQS visibilityは540秒とし、crash/retry時も重複guardを二重実行しない。最大同時実行数2は厳密single-flightを保証しないため、DynamoDB lockが必須。
- DLQ guardは最初にmain ESMをdisableし、`GetEventSourceMapping`でDisabledを確認する。続いてLambda②実行とGroup processing leaseが終了するまでquiesceし、その後DynamoDBの強整合状態を判定する。`ENQUEUED/PROCESSING`は`BLOCKING -> BLOCKED_RECORDED`へ進める。すでに`COMPLETE`ならUATを再呼出しせず完了versionを保持してGroupをblocked隔離する。矛盾状態、台帳読取失敗、quiesce失敗ではsourceをACKしない。masked failure recordを保存し、failure queue送信と`sourceAckReady`を確認した場合だけDLQ messageを終端ACKする。
- AppConfig invalid時、Lambda②はUAT I/Oを行わず、対象main ESMのdisableを要求し、timeout 30秒以内に`Disabling -> Disabled`を最大20秒確認する。確認できない場合はbatch itemをfailedとして返しCritical通知する。再配信が5回に達してDLQへ移動した場合はLambda⑤ guardがquiesceを行う。UAT停止を確認できない、guard失敗、またはin-flight処理を終了できない場合はoperatorがUAT ALB ingressを拒否する。自動停止成功とは扱わない。
- Stale processing leaseはcontrol rowの`GSI1PK=lease#00..15`, `GSI1SK=leaseUntilEpochMs`をLambda⑤が16 shard Queryで探索する。GSIは候補検索だけに使い、base row強整合Getと条件付き更新で期限/stateを再確認する。Schedulerが1分精度のため、stale lease停止時間に60秒保証を置かず実測する。
- `uat-mirror.fifo`、`uat-mirror-failure.fifo`、`uat-mirror-dlq.fifo`の用途/本文/ACKは[SQS message契約](sqs-message.md)で定義する。failure queueはoperator専用で自動consumerを置かない。再送はfailure recordから独立Roleを持つLambda④専用aliasをdirect Invokeし、Lambda④はfresh AppConfigの`uatForwardingEnabled`、ROUTE53 gateのCLOSED/freshness、GLOBAL pause/PII latchを全て確認する。いずれかが停止/不明ならHTTPを行わない。成功後にoperatorがfailure queue sourceをDeleteMessageする。main FIFOへの再投入はしない。

Queue retentionの80%（11.2日）をWarning、90%（12.6日）またはqueue固有のdrain ETAが残存期間を超える場合をCriticalとする。Main queue、DLQ、failure queueのdrain ETAは別々に計算する。一定の同一計測窓で到着率を`λ`、終端ACK率を`μ`、現在の未処理数を`N`として、`N`はVisible + NotVisible + Delayedを含める。計算順は`N=0 => ETA=0`、それ以外で`μ <= λ => ETA=∞`、それ以外は`ETA=N/(μ-λ)`とする。空キューは到着率/処理率にかかわらずETA 0であり、非空で純減しないqueueは∞とする。Main queueの到着率はSQS登録成功数、終端ACK率は通常成功ACKとfailure queueへの確実な隔離後に元Main messageをACKした数をsource messageあたり一度だけ数える。DLQの到着率はredrive数、終端ACK率はguardが隔離記録を確定してDLQ sourceをACKした数とする。Failure queueの到着率は隔離message数、終端ACK率はoperatorが解決を完了してfailure sourceを削除した数とする。failure queueへのSendMessage成功をMainとfailure queue双方の終端率へ加算して二重計上しない。ESM Disabled、Concurrency=0、または終端ACK率が到着率以下ならETAは無限大と扱う。ただし`N=0`を常に優先する。計測窓、queue depth、到着/終端ACK率はqueueごとに記録する。

## 3. ログ・Correlation ID

JSON fields: `timestamp`, `level`, `correlationId`, `requestId`, `stage`, `environment`, `method`, `routeTemplate`, `statusCode`, `durationMs`, `prodHttpDurationMs`, `sqsEnqueueDurationMs`, `retryCount`, `sqsReceiveCount`, `errorType`, `maskingPolicyVersion`, `ingressPath`。

Service Aは各論理操作で必須UUID v4 `X-Request-ID`を生成し、HTTP retryで再利用する。これをCorrelation IDとしてRelay/Prod Service B/UAT処理のログに渡す。Prod Service Bは60秒HMAC `X-Relay-Assertion`が有効なら`ingressPath=relay`、headerがなければ`direct`と記録し、Failover時もCorrelation IDで追跡できる。UAT Lambda②は同じCorrelation IDを保持する。`requestId`はDynamoDB/failure record向けopaque HMAC値として別に保持する。

出力禁止: 生body/response、Authorization、Cookie、DB password、HMAC key/hash、PIIを含むURL/ID、`X-Relay-Assertion`全文。Assertionは検証結果と`ingressPath`だけを記録する。Correlation IDをCloudWatch metric dimensionに使わない。保持7日（lab）/30日（運用想定）。

Performance attributionでは`performance.now()`相当のmonotonic clockで、`prodHttpDurationMs`をProd HTTP call直前からbounded response body読取完了まで、`sqsEnqueueDurationMs`をSQS `SendMessage` call直前から成功/失敗応答まで計測する。maskingやhandler totalとは別fieldにし、Prod response待ちとSQS enqueue待ちの重複/並行時間を加算しない。1 request 1 sanitized log eventへCorrelation IDと両durationを記録する。k6は各requestのCorrelation ID、client duration、runId、UTC run intervalを証跡へ記録する。Logs Insightsでrun intervalの個別duration distributionを取得し、verification scriptがCorrelation IDでk6 sampleと照合してp50/p95/p99を計算する。CloudWatch metric dimensionにはCorrelation IDもrequestIdも含めない。

## 4. メトリクス・アラーム

Namespace `ApiMirroring`。Dimensionは`Environment`, `Route`, `QueueName`, `ErrorType`の有限値に限定し、Correlation IDやrequestIdを入れない。custom metricはEMF standard resolution、初期上限30 series。低トラフィックp95はLatencyP95とLatencySampleCountを分け、5分窓10件未満は判定不能（NoData）として通知しない。

| Signal | 初期条件 | 評価 | TreatMissingData | 重要度/動作 |
|---|---|---|---|---|
| `RelayPrimaryProbe` / `ProdDirectProbe` | 1分ごと成功=1、失敗=0。Alarm threshold `<1` | 60秒、1/1 | breaching。Route 53 metric health check insufficient dataもUnhealthy | Primary/Secondary個別health、Route 53 Failover入力 |
| Relay protected-route auth failure | Lambda①での401/403 response count | 5分窓に1件以上でWarning、5分窓に3件以上かつ20 request以上でCritical | notBreaching（event counter） | 認証異常として調査。`/readyz`は認証を検査しないため、auth失敗だけではRoute 53 health signalを切り替えない。TC-027でRelay/direct双方のvalid/invalid tokenを確認 |
| PrimaryとSecondaryの両方不健康 | probe metricとALB target health | 1 datapoint | breaching | Critical。本番停止として扱いDNS切替だけで復旧としない |
| Prod API 5xx/停止 | 5分継続、20 requests以上かつerror rate >5%、または認証付きprobe連続失敗 | 5分、3/2 | notBreaching。probe heartbeat欠測は別alarm | Critical。Route 53 health transitionと合わせる |
| PII leak detector `PiiLeakDetected` | 1以上 | 1分、1/1 | notBreaching（event counter） | Critical。latch open、SNS即時、queue/UAT遮断 |
| Failover control uncertain | route-control write、Global pause write、Main ESM disableの全てが失敗 | 1分、1/1 | notBreaching（event counter） | Critical。Prod DNS failoverは続け、UAT状態不確実としてgate close/restart禁止 |
| DLQ visible count | 1以上 | 1分、1/1 | notBreaching | Warning + guard自動処理。guard失敗はCritical |
| Main/failure/DLQ oldest age | 60秒超かつ該当queue visible>0 | 1分、3期間中2 | notBreaching。visible alarmとのComposite | Warning。保持期限リスクはCritical |
| UAT completion latency p95 | 5分窓p95>5秒、SampleCount>=10 | 5分、3期間中2 | notBreaching。SampleCount<10はNoData | Warning |
| Masking failure | 1以上 | 5分、1/1 | notBreaching | Warning。既知PII残存とは分離し、PII leakはCritical |
| Lambda throttles / AppConfig invalid / ESM desired-state mismatch | 2連続probeまたは5分の継続条件 | 原則1分2/2 | notBreaching。Scheduler heartbeat欠測はbreaching | Warning、UAT ESM停止不成立はCritical |
| Scheduler/Lambda③ probe heartbeat | 2分間dataなし、またはhealth-checker failure queue 1件以上 | 1分、2/2 heartbeat欠測 / queue 1件 | breaching（queue countは1/1） | Critical。両health checkがUnhealthyの場合のdirect切替は保証せず、health path復旧Runbookへ |
| intentional mirroring stop | AppConfig desired stateが明示停止 | 状態metric | notBreaching | Info。通常のp95/queue Warningだけ抑制しCriticalは抑制しない |

Alarmのmissing-data条件は上表に従い個別指定する。エラーevent countやPII leak counterは欠測をエラーとして扱わない。Failover probeとscheduler heartbeatは欠測を不健全として扱う。queue ageはvisible-count alarmと組み合わせ、空queueの欠測を滞留と誤認しない。

他の監視対象: API Gateway 5XX/Latency/IntegrationLatency、Lambda①/②/③ Errors/Duration/Throttles/ConcurrentExecutions、ALB HealthyHostCount/target 5XX/TargetResponseTime、RDS CPU/Connections/FreeableMemory/FreeStorage、SQS visible/not-visible/oldest age、mask success/failure、SQS send success/failure、mirror対象外/停止件数、UAT success/failure/latency/retry/duplicate、blocked Group count/oldest time、`prodAccepted - sqsSent` Correlation ID欠損集合。

`prodAccepted-sqsSent`差分は単独の件数だけで確定しない。5分窓かつ100件以上または1%超をWarning候補とし、Correlation IDの`prodAccepted`, `sqsSent`, `uatReceived`, `uatOutcome`, `failureType`, `intentionalStop`, `failover direct`イベントで原因を区別する。Metric dimensionは低カーディナリティとし、個別追跡はLogs Insightsを使う。

CloudWatch alarm ownerは`platform-oncall`、Criticalのack目標15分/escalation30分、SNSとRunbook actionを紐付ける。DashboardはProd同期、Relay gate、UAT queue、DLQ/failure、Failover probeを分ける。

## 5. CloudWatch Logs Insights例

```text
fields @timestamp, level, stage, environment, routeTemplate, errorType, durationMs, ingressPath
| filter correlationId = "<検証時に指定したUUID>"
| sort @timestamp asc
```

本文検索を前提にしない。Correlation IDごとの欠損判定は、Relay/Direct Prod accepted、SQS sent、UAT received/outcome、failure record、intentional stopのイベント集合で行う。

## 6. AWS公式仕様

- SQS event sourceの`MaximumConcurrency`有効範囲は2〜1000: [Lambda ScalingConfig](https://docs.aws.amazon.com/lambda/latest/api/API_ScalingConfig.html)
- SQS source visibility timeoutはLambda timeoutの6倍以上を推奨し、redrive `maxReceiveCount`は5以上を推奨: [SQS event source configuration](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html)
- Lambda async invocationはthrottle/system error時にevent ageまで再試行し、破棄eventはOnFailure destinationへ送れる: [Asynchronous invocation errors](https://docs.aws.amazon.com/lambda/latest/dg/invocation-async-error-handling.html)、[Retaining failed invocation records](https://docs.aws.amazon.com/lambda/latest/dg/invocation-async-retain-records.html)
- `AsyncEventAge`と`AsyncEventsDropped`の監視対象: [Lambda async metrics](https://docs.aws.amazon.com/lambda/latest/dg/monitoring-metrics-types.html)
