# API・プロキシ詳細設計

## 1. API Gateway

- API type: Private REST API
- Resources: `ANY /` と `ANY /{proxy+}`
- Integration: Lambda proxy integration to Lambda① Alias
- Endpoint access: API Gateway VPCE + resource policy `aws:SourceVpce`
- Client name: `api.example.internal`
- Private Custom Domain API mapping: root path `/`から対象REST APIの承認済みStageへ固定。未定義のmapping、stage、base pathは受け付けない。
- Payload: JSONを初期対象。binaryは無効/対象外として明示し、必要になった場合はAllowlistを追加する。
- API Gateway private APIのpayload上限は10 MB、private APIのヘッダー合計上限は8 KBを設計上限とする。統合タイムアウトは8秒、Lambda① timeoutは7秒とし、LambdaがAPI Gatewayの応答後に継続しない。30秒遅延は同期経路ではなくLambda②の非同期障害試験で扱う。

## 2. 転送先固定

プロキシはユーザー入力からURL、scheme、host、portを作らない。Prod/UAT ALBの固定DNS名はコード側の有限な許可リストとSecrets Manager/AppConfigの検証済み設定の両方に照合する。絶対URL、`//host`、URLエンコードによるhost切替、リダイレクト先追随は禁止する。AppConfigには転送先URLを置かず、有限な`maskingPolicy`とroute flagだけを置く。

## 3. ヘッダー方針

| ヘッダー | Prod同期 | UAT非同期 |
|---|---|---|
| `Authorization` | Service Aの本番Bearerをそのまま転送（認証gate通過後） | 破棄し、Lambda②がUAT専用Secretから付与 |
| `Content-Type` | 許可 | 許可 |
| `Accept` | 許可 | 許可 |
| `Idempotency-Key` | UUID v4のみ許可 | HMAC化したopaque keyを転送 |
| `X-Request-ID` | UUID v4のみ許可。未指定はサーバー生成 | raw値は保存せず、Correlation IDとは分離したHMAC値を転送 |
| `Cookie`/`Set-Cookie` | 初期対象外 | 破棄 |
| `Host`/`X-Forwarded-*` | Relayが再構成 | 受信元由来は再構成 |
| その他 | allowlist外は破棄または仕様追加 | 原則破棄 |

## 4. 認証順序

Lambda①はマスキング・SQS登録より前に、本番Bearerの存在、形式、Secretとのconstant-time比較、必要ならscope/audienceを確認する。失敗時は401/403を返し、本番転送・SQS登録・UAT転送を行わない。成功後は本番へ通常転送し、Prodの401/403を受けた場合もUATへ送らない。認証済み業務エラーをミラー対象にする場合も、Prod応答のstatus判定後にのみSQS登録する。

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

設定更新は専用のAppConfig writer Roleだけに許可し、CodePipeline相当の承認、CloudTrail監査、JSON Schema検証、version固定、直近last-known-goodの保存を必須とする。Lambda①の実装はroute templateとmasking policy IDを有限集合で検証し、未知のID、URL、正規表現、スクリプトを拒否する。設定取得時にsignature検証が必要な環境では署名付きartifactを使う。

### Route照合と正規化

1. API Gatewayのraw pathを一度だけpercent-decodeし、二重encoding、NUL、制御文字、曖昧なdot segment、末尾slashの不一致を拒否する。
2. canonical pathとHTTP methodを作り、固定のroute templateを最長一致で照合する。
3. path parameterは`[A-Za-z0-9_-]{1,64}`だけを許可し、queryはrouteごとのallowlistで非PII項目だけを受け付ける。
4. 未登録route、曖昧なencoding、許可外queryはミラーせず、本番転送の可否は既存API契約に従う。

`Idempotency-Key`、`X-Request-ID`、pathのID、`resourceKey`は最大64文字のopaque値として扱い、SQSに保存する値はHMAC-SHA-256のhex値へ変換する。これらにメールアドレス等が入力されることを前提にせず、UUID v4以外は400で拒否する。

## 6. レスポンス変換

Lambda①はProdのstatus、許可されたresponse headers、bodyをサービスAへ返す。UATのresponseはサービスAへ混ぜない。ログにはstatus、分類、durationだけを記録し、response bodyを記録しない。
