# ADR-005 Idempotency

## 決定案

Service Aが生成する安定したIdempotency-Keyをメッセージへ渡し、UATの`idempotency_keys`テーブルと業務データ更新を同一PostgreSQLトランザクションで処理する。SQS FIFO deduplicationだけには依存しない。

## トレードオフ

サービスAが安定キーを送らない場合、送信元retryの識別は弱くなる。POSTでclient-generated IDを要求することで、生成IDの応答依存を避ける。既存業務APIがこの契約を許容しない場合はID mapping storeが必要であり、Phase 0の未解決事項とする。

\n
