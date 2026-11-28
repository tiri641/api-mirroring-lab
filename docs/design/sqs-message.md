# SQS FIFOメッセージ仕様

## メッセージ本文

```json
{
  "schemaVersion": 1,
  "correlationId": "uuid",
  "requestId": "stable-source-request-id",
  "idempotencyKey": "validated-key",
  "method": "PUT",
  "routeTemplate": "/users/:id",
  "path": "/users/usr_<hmac>",
  "query": {},
  "headers": {"content-type":"application/json","accept":"application/json"},
  "body": {"id":"usr_<hmac>","name":"masked_name_<hmac16>"},
  "resourceKey": "usr_<hmac>",
  "maskingPolicy": "user-update",
  "maskingPolicyVersion": 1,
  "hmacKeyVersion": "v1",
  "receivedAt": "2026-01-01T00:00:00Z"
}
```

実際のサンプルは疑似値だけを使う。Authorization、Cookie、DB password、HMAC key、原文body/responseは含めない。Path/query/headerの各値はmasking policyで許可されたものだけを保存する。

## FIFO属性

- `MessageGroupId`: `resourceKey`（マスキング済み）。resource keyがない場合は安定Idempotency Key。
- `MessageDeduplicationId`: `requestId`。FIFOの5分dedupは補助であり、業務冪等性の根拠ではない。
- `DelaySeconds`: 初期0。backoffはLambda②のHTTP retryまたはvisibility制御で扱う。
- `MessageAttributes`: `correlationId`, `routeTemplate`, `schemaVersion`, `maskingPolicyVersion`（PIIを含めない）。

## Failure record

failure queueには同じmasked requestに、`failureType`、`httpStatus`、`httpAttemptCount`、`sqsReceiveCount`、`firstSeenAt`、`lastSeenAt`、`manualReplayState`だけを追加する。再送は承認付き、対象Groupの依存関係確認、低速実行、結果確認を必須とする。

