# SQS FIFOメッセージ仕様

## メッセージ本文

```json
{
  "schemaVersion": 1,
  "correlationId": "uuid",
  "requestId": "hmac-request-id-64hex",
  "idempotencyKey": "hmac-idempotency-key-64hex",
  "method": "PUT",
  "routeTemplate": "/users/:id",
  "path": "/users/<masked-id-hmac32>",
  "query": {},
  "headers": {"content-type":"application/json","accept":"application/json","if-match":"\"user-v1\""},
  "body": {"id":"<masked-id-hmac32>","name":"masked_name_<hmac32>"},
  "sequence": 2,
  "resourceKey": "<group-hmac32>",
  "maskingPolicy": "user-update",
  "maskingPolicyVersion": 1,
  "hmacKeyVersion": "v1",
  "idempotencyKeyVersion": "v1",
  "receivedAt": "2026-01-01T00:00:00Z"
}
```

実際のサンプルは疑似値だけを使う。Authorization、Cookie、DB password、HMAC key、原文body/responseは含めない。Path/query/headerの各値はmasking policyで許可されたものだけを保存する。

通常・失敗いずれのSQS `SendMessage`も、UTF-8 bodyと全MessageAttributesの合計を340 KiB以下とする。失敗metadataは最大8 KiBなので、元masked envelope（bodyと引き継ぐ全属性の合計）は332 KiB以下に制限し、failure metadata追加後もfailure queue合計が340 KiBを超えないようにする。`MirrorFailureRecords`全attributeのDynamoDB item sizeは350 KiB以下とし、400 KB item上限に50 KiB以上の余裕を残す。Lambda①は通常登録前、Lambda②/⑤はfailure queue送信前に実サイズを測り、算出不能・上限超過時は送信しない。failure recordを保存できない場合はsourceをACKせずDLQ保全へ進める。raw bodyは保存しない。

`sequence`はversioned user mutation routeだけに含める正の整数で、POSTは1、成功したPUT/DELETEはProdの成功ETag versionとなる。PUT/DELETEの`If-Match`は許可headerとして保持し、Lambda②からUATへ転送する。メッセージ本文に含むFIFO group識別情報は`resourceKey`のみとし、`groupId`という別の本文属性は持たない。本文には`requestId`、`idempotencyKey`など他の契約項目も含む。Lambda①は`MessageGroupId=resourceKey`を設定し、`MirrorGroupBlocks`のpartition key `groupId`にも同じ値を格納する。Lambda⑤のDLQ guardはSQSイベントの`MessageGroupId`と本文の`resourceKey`が一致することを確認し、本文の`sequence`、`requestId`で対象recordを特定する。この対応を変更してはならない。sequence契約を持たないrouteはミラー対象外とし、GET/healthなどはSQSへ登録しない。`requestId`はLambda①がUUID v4 raw値を`mirroring/hmac/key`で`HMAC-SHA256("request-id|projectEpoch|" + rawRequestId)`として変換した64桁hexとする。`failureRecordId=requestId`であり、二重HMACは行わない。

Lambda②はUATへ送る前にDynamoDB sequence recordが`ENQUEUED`であること、Groupがblockedでないこと、`sequence=lastCompletedSequence+1`であることを確認する。sequence recordは`httpAttemptSlotsConsumed`を0から最大4まで保持する。各UAT HTTP送信の直前に、現在の処理lease/fencing tokenを条件に`httpAttemptSlotsConsumed < 4`を確認して1枠を原子的に消費する。更新結果が不明ならHTTPを送らず、次回の強整合readで判定する。4枠消費後は再配信されてもUAT HTTPを行わず、failure record保存だけを再試行する。UAT成功/同一hash再生のstatusとETag versionがsequenceに一致し、DynamoDBで`COMPLETE`/`lastCompletedSequence`更新が終わってからSQSをACKする。`PROD_ACCEPTED`、`SEND_PENDING`、`ENQUEUE_UNKNOWN`などの未確定状態はUATへ送らない。

## FIFO属性

- `MessageGroupId`: `resourceKey`（32文字のHMAC hex、64文字以内）。resource keyがない場合は登録しない。Group用secretは`mirroring/group/key`で、マスキング用key・Idempotency用keyと分離する。project epoch中のin-place rotationは禁止。
- `MessageDeduplicationId`: 通常送信はHMAC済み`idempotencyKey`（64hex）、手動再送は再送ごとに生成したopaqueな再送ID。FIFOの5分dedupは補助であり、業務冪等性の根拠ではない。
- `DelaySeconds`: 初期0。backoffはLambda②のHTTP retryまたはvisibility制御で扱う。
- `MessageAttributes`: `correlationId`, `routeTemplate`, `schemaVersion`, `maskingPolicyVersion`（PIIを含めない）。

## キュー構成

| キュー | 種別 | 用途 | 保持/ACK |
|---|---|---|---|
| `uat-mirror.fifo` | FIFO | 通常のUAT転送 | 14日、masked envelope body+全属性332 KiB以下、Visibility timeout 180秒、redrive policyの`maxReceiveCount=5`（初回受信を含む5回の配信後DLQへ移動）。UAT成功、またはfailure queueの`sourceAckReady`確認後にACK |
| `uat-mirror-dlq.fifo` | FIFO | Lambda②の予期しないhandler失敗 | 14日、Visibility timeout 540秒以上。Main queueからのredrive先。DLQ guardがmain ESMを停止・Groupをblocked化し、masked failure recordをfailure queueへ送信して`sourceAckReady`を確認するまでの保護再受信。永続化済みならguardは成功応答してDLQ messageを終端ACKする |
| `uat-mirror-failure.fifo` | FIFO | permanent error、retry exhausted、blockedGroup | 14日。body+全属性340 KiB以下（masked envelope 332 KiB以下+failure metadata 8 KiB以下）。`MessageGroupId=resourceKey`、`MessageDeduplicationId=failureRecordId`、manualReplayStateを付けて手動再送 |

failure queueをmain queueへ再投入しない。通常の手動replay前にoperatorはmain ESM Disabled、Lambda② executions=0、in-flight=0、対象sequenceとUAT versionの一致を確認する。確認できない場合はInvokeしない。

operatorはfailure recordを`READY`へ条件付き更新し、failureRecordIdとattemptIdだけを指定して独立Roleを持つLambda④の専用aliasを同期Invokeする。Lambda④もDynamoDBの処理lease/fencing tokenが有効な場合は拒否し、各replay前にfailure recordを強整合readして条件付きclaimする。GroupがBLOCKED、対象sequenceが`lastCompletedSequence+1`、UATの既存versionがsequence-1または同一Idempotency-Keyの完了versionであることを確認する。

さらに、`MirrorCircuitState(PK=ROUTE53, SK=PRIMARY_RECOVERY)`の`failoverGapGate=CLOSED`かつ`lastProbeAt`が150秒以内、`GLOBAL/CONTROL`の`piiEmergencyStop=false`・`uatForwardingPaused=false`、最新取得したAppConfigの`uatForwardingEnabled=true`を全て確認できた場合だけ、同じIdempotency-KeyでUATへ直接再送する。AppConfig取得/検証失敗、各stateの欠落・不正・read failure・stale時はUAT I/Oを行わない。通常のLambda② consumerはBLOCKED Groupを処理しない。Lambda④だけがDDBの`READY`・failureRecordId・sequence・attemptIdの条件付きleaseを満たす1件を処理し、後続sequenceはmain ESM停止中のqueue内に保持する。Lambda④はmain/DLQ/failure queueにアクセスせず、ESMも操作しない。

各failure recordは`manualReplayAttemptsConsumed < 3`を条件にHTTP送信前に1回分を原子的に予約する。予約後のcrash/timeoutでは枠を戻さないため、別attemptIdや結果不明でもrecord単位のHTTP replayは最大3回となる。Group再開roundは同一`MirrorGroupBlocks` key上の`manualReplayRoundsConsumed < 3`を条件に、`ADD manualReplayRoundsConsumed :one`とactor/attemptId/changeId記録を一つのUpdateItemで原子的に行ってから解除する。これにより同じGroup内の異なるfailure recordをまたぐround上限を永続化する。予約後はcrash/timeoutでも枠を戻さない。4回目のfailure record replay・Group再開は新しいattemptIdでも拒否・監査する。

UAT応答と版数を確認後、Lambda④はsequenceをCOMPLETEにするがGroupはBLOCKEDのままにする。operatorはUAT結果・監査記録を確認してmanual roundを条件付き予約してからGroupを解除し、その後main ESMを再開する。DLQ guardがUAT処理後・元message ACK前のクラッシュを検出し、sequenceが既にCOMPLETEの場合は再送対象にしない。operatorはUATの業務結果と版数、COMPLETE台帳を照合し、failure recordを`RESOLVED_NO_REPLAY`へ監査付き更新してからGroup roundを条件付き予約・解除する。この経路でLambda④を呼び出してはならない。超過時は停止・エスカレーションし、UATデータの手動修復は別承認とする。

## Failure record

failure queueのFIFO属性は`MessageGroupId=resourceKey`、`MessageDeduplicationId=failureRecordId`とする。resourceKeyがないglobal failureは固定のopaque group keyへ隔離し、業務APIへ再送しない。failureRecordIdはopaque `requestId`と同一値にする。Failure queue messageはLambda②による自動再配信を受けず、manual replayは承認されたoperatorのdirect Invoke経路だけで行う。

failure queue messageには同じmasked requestと`failureRecordId`、`failureType`、`httpStatus`、累積`httpAttemptCount`、`sqsReceiveCount`、`firstSeenAt`、`lastSeenAt`、`manualReplayState`、`blockedGroup`を含める。`failureDeliveryState`の正本はMirrorFailureRecordsの属性であり、SQS message bodyには含めない。状態遷移は`pending -> sent -> sourceAckReady`とする。`sourceAckReady`はアプリケーションが元メッセージの成功応答を返せる状態であり、SQSが実際に削除したことを意味しない。SendMessage後・台帳更新前のクラッシュではfailure queueに重複messageが生じ得るため、operatorは`failureRecordId`を使う条件付きclaimとmanualReplayStateで再実行を一度だけ許可する。SQS FIFOの5分dedupは補助策でありexactly-once保証ではない。`blockedGroup=true`の場合はgateが開くまでmanual replayを含むUAT呼出しを行わない。DLQ guardはmain ESMをDisabledへ更新し、MirrorGroupBlocksの`BLOCKED_RECORDED`とMirrorFailureRecordsの`sourceAckReady`を確認した場合だけDLQ messageを成功応答する。確認できない場合はfailed itemとして保持する。DLQ guardがmain ESMをDisabledへ更新できない場合はmanual replayを禁止し、UAT ALB拒否へエスカレーションする。
