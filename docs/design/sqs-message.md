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
  "headers": {"content-type":"application/json","accept":"application/json"},
  "body": {"id":"<masked-id-hmac32>","name":"masked_name_<hmac32>"},
  "resourceKey": "<group-hmac32>",
  "maskingPolicy": "user-update",
  "maskingPolicyVersion": 1,
  "hmacKeyVersion": "v1",
  "idempotencyKeyVersion": "v1",
  "receivedAt": "2026-01-01T00:00:00Z"
}
```

実際のサンプルは疑似値だけを使う。Authorization、Cookie、DB password、HMAC key、原文body/responseは含めない。Path/query/headerの各値はmasking policyで許可されたものだけを保存する。

## FIFO属性

- `MessageGroupId`: `resourceKey`（32文字のHMAC hex、64文字以内）。resource keyがない場合は登録しない。Group用HMAC keyはマスキング用key・Idempotency用keyと分離し、14日間のqueue drain完了前にローテーションしない。
- `MessageDeduplicationId`: 通常送信は`requestId`（HMAC済み64hex）、手動再送は再送ごとに生成したopaqueな再送ID。FIFOの5分dedupは補助であり、業務冪等性の根拠ではない。
- `DelaySeconds`: 初期0。backoffはLambda②のHTTP retryまたはvisibility制御で扱う。
- `MessageAttributes`: `correlationId`, `routeTemplate`, `schemaVersion`, `maskingPolicyVersion`（PIIを含めない）。

## キュー構成

| キュー | 種別 | 用途 | 保持/ACK |
|---|---|---|---|
| `uat-mirror.fifo` | FIFO | 通常のUAT転送 | 14日。UAT成功またはfailure queue送信成功後にACK |
| `uat-mirror-dlq.fifo` | FIFO | Lambda②の予期しないhandler失敗 | 14日。元queueのredrive先。`maxReceiveCount=2`。HTTP retryではなく、stale lease guardがESMを止めるまでの保護再受信 |
| `uat-mirror-failure.fifo` | FIFO | 400/401/403/404、retry exhausted、blockedGroup | 14日。manualReplayStateを付けて手動再送 |

failure queueからの再送先は`uat-mirror.fifo`に限定し、任意queueへの送信を禁止する。再送はoperator承認、同一Groupの後続保留/依存確認、再送ごとの新しいdeduplication ID、低速実行、監査記録を必須とする。1メッセージあたりのmanual replayは最大3回、Groupの再開ラウンドも最大3回とし、超過時は再送を停止してエスカレーションする。SQSの5分dedupで消える可能性があるため、送信APIの成功だけで業務再送完了とは扱わず、UAT DB結果を確認する。

## Failure record

failure queueには同じmasked requestに、`failureType`、`httpStatus`、`httpAttemptCount`、`sqsReceiveCount`、`firstSeenAt`、`lastSeenAt`、`manualReplayState`、`blockedGroup`を追加する。`blockedGroup=true`の場合は先行メッセージの解決までUAT呼出しを行わない。再送は承認付き、対象Groupの依存関係確認、低速実行、結果確認を必須とする。
