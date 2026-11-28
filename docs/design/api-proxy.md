# API・プロキシ詳細設計

## 1. API Gateway

- API type: Private REST API
- Resources: `ANY /` と `ANY /{proxy+}`
- Health resources: `GET /healthz` is a liveness response (`ok`) that never calls Prod/UAT or SQS. `GET /readyz` is a separate unauthenticated, side-effect-free readiness probe for the HA profile: Lambda① calls the fixed Prod `GET /health` with a 1-second timeout and returns `ok` only when the relay and Prod path are healthy. It never calls UAT or changes data. Business resources remain Bearer-authenticated.
- Integration: Lambda proxy integration to Lambda① Alias
- Endpoint access: API Gateway VPCE + resource policy `aws:SourceVpce`
- Client name: `api.example.internal`
- Private Custom Domain API mapping: root path `/`から対象REST APIの承認済みStageへ固定。未定義のmapping、stage、base pathは受け付けない。
- Payload: JSONを初期対象。binaryは無効/対象外として明示し、必要になった場合はAllowlistを追加する。
- API Gateway private APIのpayload上限は10 MB、private APIのヘッダー合計上限は8 KBだが、ミラー対象routeの有効payload上限はSQS本文上限（1 MiB）より小さい512 KiBに固定する。判定値はマスキング後のUTF-8 JSON本文とSQS MessageAttributesをAWS SDKの`SendMessage`入力単位で測定する。本文は`Buffer.byteLength(MessageBody,"utf8")`、各属性はName/DataTypeとString/NumberのUTF-8 byte、Binaryのraw byteを合算し、属性の型・名前を省略しない。`<= 512 * 1024`だけを許可し、512KiB+1 byteは`mirrorPayloadTooLarge`としてSQSへ送らず、本番応答を優先する。統合タイムアウトは8秒、Lambda① timeoutは7秒とし、LambdaがAPI Gatewayの応答後に継続しない。30秒遅延は同期経路ではなくLambda②の非同期障害試験で扱う。

## 2. 転送先固定

プロキシはユーザー入力からURL、scheme、host、portを作らない。Prod/UAT ALBの固定DNS名はコード側の有限な許可リストとSecrets Manager/AppConfigの検証済み設定の両方に照合する。絶対URL、`//host`、URLエンコードによるhost切替、リダイレクト先追随は禁止する。AppConfigには転送先URLを置かず、有限な`maskingPolicy`とroute flagだけを置く。

## 3. ヘッダー方針

| ヘッダー | Prod同期 | UAT非同期 |
|---|---|---|
| `Authorization` | Service Aのclient Bearerを認証gateで検証後、Lambda①がProd relay tokenへ置換 | 破棄し、Lambda②がUAT relay専用Secretから付与 |
| `Content-Type` | 許可 | 許可 |
| `Accept` | 許可 | 許可 |
| `Idempotency-Key` | 変更系routeではUUID v4を必須 | HMAC化したopaque keyを転送 |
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

設定更新は専用のAppConfig writer Roleだけに許可し、CodePipeline相当の承認、CloudTrail監査、JSON Schema検証、version固定を必須とする。監査目的で直近versionを保存しても、取得・署名・schema・version・期限のいずれかが失敗したときに実行へ使ってはならない。Lambda①の実装はroute templateとmasking policy IDを有限集合で検証し、未知のID、URL、正規表現、スクリプトを拒否する。設定取得時にsignature検証が必要な環境では署名付きartifactを使う。

### Route照合と正規化

1. API Gatewayのraw pathを一度だけpercent-decodeし、二重encoding、NUL、制御文字、曖昧なdot segment、末尾slashの不一致を拒否する。
2. canonical pathとHTTP methodを作り、固定のroute templateを最長一致で照合する。
3. path parameterは`[A-Za-z0-9_-]{1,64}`だけを許可し、queryはrouteごとのallowlistで非PII項目だけを受け付ける。
4. AppConfig未登録routeは「ミラーしないが本番へ送る」対象になり得る。ただし、本番へ送れるroute自体はService B共通コードの有限な`prodRouteAllowlist`に事前登録し、method/path/queryの非PII契約を満たすものだけとする。allowlist外、曖昧なencoding、許可外query、重複queryは本番へも送らず400/404とする。直接Failover時のService Bも同じallowlistと検証を使うため、任意のPII path/queryがALB access logへ到達しない。

変更系のミラー対象route（POST/PUT/DELETE）は、Service Aが生成したUUID v4形式の`Idempotency-Key`を必須とする。欠落・不正形式はRelayとService Bの双方で400とし、SQSへ送らない。`X-Request-ID`もUUID v4のみを受け付け、未指定時はサーバーがUUID v4を生成する。pathのresource IDはPIIではないUUID v4またはroute固有に承認された非PII opaque値だけを許可し、名前・メールアドレスなどをIDに使うrouteはミラー対象外とする。SQSに保存するIDはHMAC-SHA-256のhex値へ変換し、raw入力を保存しない。`resourceKey`は32文字のHMAC hex値（128 bit）に固定し、SQSの64文字制限を満たす。Lambda②はUAT HTTP接続直前にも`uatForwardingEnabled`、緊急kill switch、UAT tokenの有効性を再確認する。すでに確立したHTTP接続を完全中断できないため、緊急停止はUAT ALB側のSG拒否またはtoken revokeを先行する。

本番Failover時はService B自身が同じ環境のBearer検証Secretを参照して認証する。Lambda①が認証済みであることを信頼するだけの実装は禁止する。Relay経路と直接ALB経路で、必須Idempotency-Key、認証、route/schema/statusの契約を共通化する。

## 6. レスポンス変換

Lambda①はProdのstatus、許可されたresponse headers、bodyをサービスAへ返す。UATのresponseはサービスAへ混ぜない。ログにはstatus、分類、durationだけを記録し、response bodyを記録しない。
