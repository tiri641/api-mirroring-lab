# ADR-001 SQS FIFOと非同期転送

## 背景

UAT障害や過負荷が本番同期APIへ波及しないよう、UAT転送を非同期化し、同一リソースの順序を保つ必要がある。

## 選択肢

1. 同期二重送信: レイテンシと障害波及が大きい。
2. EventBridge: routingは得意だが、今回の厳密なGroup順序・FIFO dedupに合わない。
3. SQS Standard: 安価だが順序保証なし。
4. SQS FIFO: MessageGroup単位の順序と重複排除を提供。

## 決定案

SQS FIFO + Lambda Event Source Mapping + DLQを採用する。MessageGroupIdはマスク済みresource key、業務重複はUAT DBのIdempotency Keyで防ぐ。

## トレードオフ

FIFOの順序はキューへの登録順であり、Service Aの発生順やLambda①の並行実行順ではない。少数のGroupでは並列性が落ち、DLQ移動で後続順序が止まる可能性がある。失敗時は同一Groupを保留し、手動再送と業務影響を確認する。

\n
