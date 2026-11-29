# ADR-004 決定的マスキング

## 決定案

許可されたfield pathに対してHMAC-SHA-256を使い、形式を維持する決定的なoutputを生成する。HMAC keyはSecrets Managerで管理し、SQS/DLQ/ログはmasked valueだけを扱う。

## 理由

登録・更新・削除で同一の論理IDを同じ値へ変換する必要がある。単純なrandom tokenではUATのリソース整合性を保てない。HMAC入力は`fieldTransformId|fieldTransformVersion|semanticFieldId|normalizedValue`とし、routeごとの`policyId`は含めない。route間で同じIDを参照しても変換結果を一致させる。

## トレードオフ

完全匿名化ではなく、低エントロピー値の相関リスクがある。各出力は少なくとも128 bit（hex 32文字）を使い、`fieldTransformId|fieldTransformVersion|semanticFieldId|normalizedValue`でdomain separationする。route policy IDはHMAC入力に含めない。path/bodyで同じ論理IDは同じsemantic field IDへ対応付ける。マスキング用key、MessageGroup用key、Idempotency用keyは分離する。稼働中のkey rotationでresource identityが変わるため、labではin-place rotationをせず、全queue/record解決とUAT DB resetを伴うproject epoch更新だけを許可する。データを保持したままのkey rotationにはstable mapping/re-key機構が必要で、対象外とする。未知フィールドを自動推定して完全にマスクする設計ではなく、route schemaを保守する負担がある。
