# API・プロキシ詳細設計

## 1. API Gateway

- API type: Private REST API
- Resources: `ANY /` と `ANY /{proxy+}`
- Integration: Lambda proxy integration to Lambda① Alias
- Endpoint access: API Gateway VPCE + resource policy `aws:SourceVpce`
- Client name: `api.example.internal`
- Payload: JSONを初期対象。binaryは無効/対象外として明示し、必要になった場合はAllowlistを追加する。
- API Gateway private APIのpayload上限は10 MB、private APIのヘッダー合計上限は8 KBを設計上限とする。統合タイムアウトは保守的に8秒（Lambda timeout 10秒）にし、29秒超設定は採用しない。

## 2. 転送先固定

プロキシはユーザー入力からURL、scheme、host、portを作らない。Prod ALBの固定DNS名はSecrets Manager/AppConfigの検証済み設定から読み、起動時に許可リストへ照合する。絶対URL、`//host`、URLエンコードによるhost切替、リダイレクト先追随は禁止する。

## 3. ヘッダー方針

| ヘッダー | Prod同期 | UAT非同期 |
|---|---|---|
| `Authorization` | Service Aの本番Bearerをそのまま転送（認証gate通過後） | 破棄し、Lambda②がUAT専用Secretから付与 |
| `Content-Type` | 許可 | 許可 |
| `Accept` | 許可 | 許可 |
| `Idempotency-Key` | 許可・形式検証 | マスキングせず安定キーとして転送（PII形式は禁止） |
| `X-Request-ID` | 許可・長さ/文字検証 | Correlation IDとは分離して転送 |
| `Cookie`/`Set-Cookie` | 初期対象外 | 破棄 |
| `Host`/`X-Forwarded-*` | Relayが再構成 | 受信元由来は再構成 |
| その他 | allowlist外は破棄または仕様追加 | 原則破棄 |

## 4. 認証順序

Lambda①はマスキング・SQS登録より前に、本番Bearerの存在、形式、Secretとのconstant-time比較、必要ならscope/audienceを確認する。失敗時は401/403を返し、本番転送・SQS登録・UAT転送を行わない。成功後は本番へ通常転送し、400など認証済み業務エラーは設定に従ってミラー対象にできる。Prodの401/403を受けた場合もUATへ送らない。

この検証はハンズオンの暫定Bearer方式である。実運用でJWT/JWKSやmTLSなどに変更する場合はLambda①のauth adapterと契約テストを変更する必要があり、AppConfigだけでは切替できない。

## 5. AppConfigルート設定

```json
{
  "schemaVersion": 1,
  "mirroringEnabled": true,
  "sqsEnqueueEnabled": true,
  "uatForwardingEnabled": true,
  "routes": [
    {"method":"POST","path":"/users","enabled":true,"maskingPolicy":"user-create"},
    {"method":"GET","path":"/users","enabled":false},
    {"method":"GET","path":"/users/:id","enabled":false},
    {"method":"PUT","path":"/users/:id","enabled":true,"maskingPolicy":"user-update"},
    {"method":"DELETE","path":"/users/:id","enabled":true,"maskingPolicy":"user-delete"},
    {"method":"POST","path":"/payments","enabled":false}
  ]
}
```

未登録route、schema不正、AppConfig取得失敗、ポリシー不整合はUAT転送OFF。本番同期は継続する。`GET /health`などの運用APIは原則ミラー対象外とする。

## 6. レスポンス変換

Lambda①はProdのstatus、許可されたresponse headers、bodyをサービスAへ返す。UATのresponseはサービスAへ混ぜない。ログにはstatus、分類、durationだけを記録し、response bodyを記録しない。

