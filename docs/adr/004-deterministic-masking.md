# ADR-004 決定的マスキング

## 決定案

許可されたfield pathに対してHMAC-SHA-256を使い、形式を維持するpolicy-specific outputを生成する。HMAC keyはSecrets Managerで管理し、SQS/DLQ/ログはmasked valueだけを扱う。

## 理由

登録・更新・削除で同一入力から同一IDを得る必要がある。単純なrandom tokenではUATのリソース整合性を保てない。

## トレードオフ

完全匿名化ではなく、低エントロピー値の相関リスクがある。出力は少なくとも128 bit（hex 32文字）を使い、`policyVersion|fieldPath|normalizedValue`でdomain separationする。マスキング用keyとMessageGroup用keyは分離する。key rotationにはversionと14日以上のqueue drain期間が必要で、in-flight messageが残る間はGroup keyを変更しない。未知フィールドを自動推定して完全にマスクする設計ではなく、route schemaを保守する負担がある。
