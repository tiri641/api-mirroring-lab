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

`sequence`はversioned user mutation routeだけに含める正の整数で、POSTは1、成功したPUT/DELETEはProdの成功ETag versionとなる。PUT/DELETEの`If-Match`は許可headerとして保持し、Lambda②からUATへ転送する。メッセージ本文に含むFIFO group識別情報は`resourceKey`のみとし、`groupId`という別の本文属性は持たない。本文には`requestId`、`idempotencyKey`など他の契約項目も含む。Lambda①は`MessageGroupId=resourceKey`を設定し、`MirrorGroupBlocks`のpartition key `groupId`にも同じ値を格納する。Lambda⑤のDLQ guardはSQSイベントの`MessageGroupId`と本文の`resourceKey`が一致することを確認し、本文の`sequence`、`requestId`で対象recordを特定する。この対応を変更してはならない。sequence契約を持たないrouteはミラー対象外とし、GET/healthなどはSQSへ登録しない。`requestId`はLambda①がUUID v4 raw値を`mirroring/hmac/key`で`HMAC-SHA256("request-id|projectEpoch|" + rawRequestId)`として変換した64桁hexとする。`failureRecordId=requestId`であり、二重HMACは行わない。

Lambda②はUATへ送る前にDynamoDB sequence recordが`ENQUEUED`であること、Groupがblockedでないこと、`sequence=lastCompletedSequence+1`であることを確認する。UAT成功/同一hash再生のstatusとETag versionがsequenceに一致し、DynamoDBで`COMPLETE`/`lastCompletedSequence`更新が終わってからSQSをACKする。`PROD_ACCEPTED`、`SEND_PENDING`、`ENQUEUE_UNKNOWN`などの未確定状態はUATへ送らない。

## FIFO属性

- `MessageGroupId`: `resourceKey`（32文字のHMAC hex、64文字以内）。resource keyがない場合は登録しない。Group用secretは`mirroring/group/key`で、マスキング用key・Idempotency用keyと分離する。project epoch中のin-place rotationは禁止。
- `MessageDeduplicationId`: 通常送信はHMAC済み`idempotencyKey`（64hex）、手動再送は再送ごとに生成したopaqueな再送ID。FIFOの5分dedupは補助であり、業務冪等性の根拠ではない。
- `DelaySeconds`: 初期0。backoffはLambda②のHTTP retryまたはvisibility制御で扱う。
- `MessageAttributes`: `correlationId`, `routeTemplate`, `schemaVersion`, `maskingPolicyVersion`（PIIを含めない）。

## キュー構成

| キュー | 種別 | 用途 | 保持/ACK |
|---|---|---|---|
| `uat-mirror.fifo` | FIFO | 通常のUAT転送 | 14日、Visibility timeout 180秒、redrive policyの`maxReceiveCount=5`（初回受信を含む5回の配信後DLQへ移動）。UAT成功、またはfailure queueの`sourceAckReady`確認後にACK |
| `uat-mirror-dlq.fifo` | FIFO | Lambda②の予期しないhandler失敗 | 14日、Visibility timeout 540秒以上。Main queueからのredrive先。DLQ guardがmain ESMを停止・Groupをblocked化し、masked failure recordをfailure queueへ送信して`sourceAckReady`を確認するまでの保護再受信。永続化済みならguardは成功応答してDLQ messageを終端ACKする |
| `uat-mirror-failure.fifo` | FIFO | permanent error、retry exhausted、blockedGroup | 14日。`MessageGroupId=resourceKey`、`MessageDeduplicationId=failureRecordId`、manualReplayStateを付けて手動再送 |

failure queueをmain queueへ再投入しない。通常の手動replayはmain ESMをDisabled・in-flight=0にしたまま、operatorがfailure recordを`READY`へ条件付き更新し、failureRecordIdとattemptIdだけを指定して独立Roleを持つLambda④の専用aliasを同期Invokeする。Lambda④はDynamoDBからmasked envelopeを取得し、GroupがBLOCKED、対象sequenceが`lastCompletedSequence+1`、UATの既存versionがsequence-1または同一Idempotency-Keyの完了versionであることを確認してから、同じIdempotency-KeyでUATへ直接再送する。通常のLambda② consumerはBLOCKED Groupを処理しない。Lambda④だけがDDBの`READY`・failureRecordId・sequence・attemptIdの条件付きleaseを満たす1件を処理し、後続sequenceはmain ESM停止中のqueue内に保持する。Lambda④はmain/DLQ/failure queueへアクセスせず、ESMも操作しない。UAT応答と版数を確認後、Lambda④はsequenceをCOMPLETEにするがGroupはBLOCKEDのままにする。operatorはUAT結果・監査記録を確認してGroupを条件付き解除し、その後main ESMを再開する。DLQ guardがUAT処理後・元message ACK前のクラッシュを検出し、sequenceが既にCOMPLETEの場合は再送対象にしない。operatorはUATの業務結果と版数、COMPLETE台帳を照合し、failure recordを`RESOLVED_NO_REPLAY`へ監査付き更新してからGroupを条件付き解除する。この経路でLambda④を呼び出してはならない。失敗・結果不明時はGroupを解除せず、同じrecordに最大3回、Group再開round最大3回までを許可する。超過時は停止・エスカレーションし、UATデータの手動修復は別承認とする。

## Failure record

failure queueのFIFO属性は`MessageGroupId=resourceKey`、`MessageDeduplicationId=failureRecordId`とする。resourceKeyがないglobal failureは固定のopaque group keyへ隔離し、業務APIへ再送しない。failureRecordIdはopaque `requestId`と同一値にする。Failure queue messageはLambda②による自動再配信を受けず、manual replayは承認されたoperatorのdirect Invoke経路だけで行う。

failure queue messageには同じmasked requestと`failureRecordId`、`failureType`、`httpStatus`、`httpAttemptCount`、`sqsReceiveCount`、`firstSeenAt`、`lastSeenAt`、`manualReplayState`、`blockedGroup`を含める。`failureDeliveryState`の正本はMirrorFailureRecordsの属性であり、SQS message bodyには含めない。状態遷移は`pending -> sent -> sourceAckReady`とする。`sourceAckReady`はアプリケーションが元メッセージの成功応答を返せる状態を意味し、SQSが実際に削除したことをアプリケーションが観測した状態ではない。SendMessage後に台帳更新前のクラッシュが起きるとfailure queueに重複messageが生じ得るため、operatorは`failureRecordId`を使う条件付きclaimとmanualReplayStateで再実行を一度だけ許可する。SQS FIFOの5分dedupは補助策でありexactly-once保証ではない。`blockedGroup=true`の場合はmanual replay以外のUAT呼出しを行わない。DLQ guardはmain ESMをDisabledへ更新し、MirrorGroupBlocksの`BLOCKED_RECORDED`とMirrorFailureRecordsの`sourceAckReady`を確認した場合だけDLQ messageを成功応答する。確認できない場合はfailed itemとして保持する。DLQ guardがmain ESMをDisabledへ更新できない場合はmanual replayを禁止し、UAT ALB拒否へエスカレーションする。
