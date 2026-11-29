# ADR-009: ユーザー一覧のページ分割

## 状況

全件一覧はデータ増加に伴い2 MiBを超え、直接接続では成功してもRelayが上限を超えたProd応答を502に変換する。Service A固定前に通常のAPI契約で解消する必要がある。

## 決定

`GET /users`は最大100件、既定100件とし、UUIDをバイト順に並べる。`limit`と直前ページの`nextCursor`を`after`に指定する。最終ページは`nextCursor: null`。固定Service Aは全ページを取得し、Relayは同じqueryを検証してProdへ転送する。Unicode文字列の長さはコードポイント数とし、最大値とJSON escapeを含むページが2 MiB以内であることを検証する。

## 結果と検証

ページ間で共通のDB snapshotは保持しないため、走査中の並行追加や削除によって結果が変わり得る。厳密なsnapshot一覧は本契約の対象外。TC-025でcursor順序、境界値、重複・不正queryと直接/Relay互換、TC-037で最大サイズの応答を検証する。Phase 3のAWS経路の検証は未実施である。
