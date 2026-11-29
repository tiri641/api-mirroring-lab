# API・プロキシ詳細設計

## 1. API Gateway

- API type: Private REST API
- Resources: `ANY /` と `ANY /{proxy+}`
- Health resources: `GET /healthz` is a liveness response (`ok`) that never calls Prod/UAT or SQS. `GET /readyz` is an unauthenticated, side-effect-free probe: Lambda① calls fixed Prod `GET /health` with a 1-second timeout and returns `ok` only when the relay and Prod DB readiness are healthy. It never calls UAT or changes data. Business resources remain Bearer-authenticated.
- Integration: Lambda⑥ Payload GuardをREST APIのREQUEST authorizerとしてintegration前に実行し、body-bearing operationのContent-Length、request path/query、header値合計を確認してからLambda① Aliasへproxy integrationする。REQUEST authorizer eventにはbodyは含まれないが全request headersが含まれ得る。実装はbody-bearing operationでContent-Lengthを一つだけ許可し、値を厳密な10進byte数として検証する。Lambda⑥ Content-Length limit=2,097,152 bytes。bodyless GET/DELETEはContent-Lengthなしまたは0だけ許可し、Transfer-Encodingまたは非0 bodyを拒否する。body-bearing operationのContent-Lengthの曖昧・欠落・不正・上限超過、bodyless operationへのbody、path/query・header予算超過はintegration前に拒否する。header値は必要なbyte lengthだけ計算する。header値をserialize/logしない。event全体もserialize/logしない。Authorizer cacheは0秒。Lambda⑥はSecret/Prod/SQS/DynamoDB権限を持たず、API GatewayからのInvokeはfunction resource policyで対象REST API/SourceArn/SourceAccountに限定する。
- Endpoint access: API Gateway VPCE + resource policy `aws:SourceVpce`
- Client name: `api.example.internal`
- Private Custom Domain API mapping: root path `/`から対象REST APIの承認済みStageへ固定。未定義のmapping、stage、base pathは受け付けない。
- Payload: JSONを初期対象。binaryは無効/対象外として明示し、必要になった場合はAllowlistを追加する。
- AWS API Gateway REST API request body上限は10 MB、Private APIのcombined header values上限は8,000 bytes、private API URL上限は8,192 characters、Lambda同期Invoke request/response payload上限は各6 MBである。request bodyをLambda①へ渡す前にLambda⑥ REQUEST authorizerが`Content-Length`を検査し、invalid/missing/ambiguous/chunkedまたは上限超過はLambda authorizerのUnauthorized応答と`UNAUTHORIZED` GatewayResponse status override 413で拒否する。bodyless operationはContent-Lengthなしまたは0を許可する。API Gateway自身の10 MB/8,192-character/8,000-byte超過はAWS側でauthorizerより前に拒否され得るため、Lambda① invocationとProd HTTPが0回であることをPoCで確認する。Lambda⑥は固定Log Groupへsanitized JSON logを出し、CloudWatch Logs以外へnetwork egressできない（詳細は[Network設計](network-dns-tls.md)）。API Gateway自身の10 MB超過は既定`REQUEST_TOO_LARGE` 413を使う（このGatewayResponseのcustomizationは使わない）。AWS docsはREQUEST authorizerのheaders/path/query入力とGatewayResponse status overrideを定義するが、API Gatewayが生成/正規化するContent-Length、chunked requestおよびmulti-value header表現は文書だけでは確定しないため、Phase 3で実リクエストのPoCを必須とする。PoCはnormal、keep-alive、chunked、bodyless GET/DELETE、body-bearing POST/PUT、header欠落/重複/不一致を対象に、Lambda⑥が受けるheader representation、byte計数、request-target長、413応答、Lambda① invocation 0回、Prod HTTP 0回を確認する。PoCでService Aの既存HTTP clientに対して各境界を安全に強制できると証明できない場合はDNSを切り替えず、代替案を含めて設計を再承認する。

| 上限 | 値 |
|---|---:|
| JSON request body maximum | 2,097,152 bytes |
| Lambda⑥ Content-Length authorizer maximum | 2,097,152 bytes |
| Prod response body maximum | 2,097,152 bytes |
| Request path+query maximum | 7,000 characters |
| Request combined header values maximum | 7,500 bytes |
| Private API URL hard maximum | 8,192 characters |
| Private API combined header values hard quota | 8,000 bytes |
| REST API method ARN hard quota | 1,600 bytes |
| Reserved authority/stage/mapping overhead | 1,192 characters |
| Serialized Lambda① request/response envelope maximum | 5 MiB |

上限はraw JSON body bytes、percent-encoded absolute URL characters、request header valuesのUTF-8 byte合計を別々に扱う。AWSのPrivate API header quotaはheader namesを含まず、combined header values 8,000 bytesである。アプリケーション予算はheader values 7,500 bytesとし、AWS上限に500 bytesの余裕を残す。path+queryは7,000 characters、固定scheme/authority/stage/mappingに1,192 charactersを予約し、absolute URLを8,192 characters以内にする。REQUEST authorizerが受け取るpath/queryとmulti-value headersの表現が実際のHTTP requestと一致するかはPhase 3 PoCで確認し、差異・計数不能時はDNSを切り替えない。

REST APIのmethod ARNには1,600 bytesの独立上限があり、path parameterによる超過はAPI Gatewayの414となる。7,000-character予算はこの制約を拡張しない。

許可する実HTTP入力について、Unicode・escape-heavy JSONと最大metadataを組み合わせ、serialized Lambda① request eventが5 MiB以下であることをPhase 3 PoCで確認する。AWS側のserializationが未確定のため、根拠を確認できなければDNS切替を止める。Lambda①ではhandler入口で再serializeしたUTF-8 eventの5 MiB capとraw body上限を確認し、超過・計数不能はProd前に本文なし413とする。この確認は既にinvokeされたeventの防御であり、上流のLambda同期Invoke 6 MB制約は別に適用される。各試験は[TC-037](../testing/acceptance-tests.md)の条件を用いる。Lambda①はProd responseをstreaming size cap付きで読み、response bodyが2 MiBまたはserialized envelopeが5 MiBを超えた場合はbodyを破棄したsanitized 502とmetric/alertを返す（Prod処理後のため413とはしない）。binary、multipart、Base64 bodyは初期対象外とする。

AWS公式根拠: [REST API quotas](https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-execution-service-limits-table.html)（Private API 8,000-byte headers、10 MB payload、private integration timeout）、[REQUEST authorizer input](https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-lambda-authorizer-input.html)（headers/path/query/context inputs）、[Gateway response types](https://docs.aws.amazon.com/apigateway/latest/developerguide/supported-gateway-response-types.html)と[custom GatewayResponse](https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-gateway-response-using-the-console.html)（`UNAUTHORIZED`とstatus override）、[Lambda Invoke](https://docs.aws.amazon.com/lambda/latest/api/API_Invoke.html)（sync payload 6 MB）。これらの仕様はauthorizerがcontent-lengthをどう生成/正規化するかを確定しない。
- ミラー対象routeでは通常masked envelope body+全属性を332 KiB以下、failure metadataを8 KiB以下、failure queue body+全属性を340 KiB以下、`MirrorFailureRecords`全属性を350 KiB以下に制限する。DynamoDBの400 KB item上限に対し50 KiB以上の余裕を残す。サイズはUTF-8 JSON本文、MessageAttributes名/型/値、DynamoDB attribute名/値をAWSのサイズ算出規則で測る。超過・算出不能はSQSへ送らず、本番応答を優先する。TC-030はnormal payload、metadata、failure queue合算、DynamoDB itemを個別に確認する。統合timeoutは8秒、Lambda① timeoutは7秒とし、LambdaがAPI Gateway応答後に継続しない。30秒遅延はLambda②の非同期障害試験で扱う。

## 2. 転送先固定

プロキシはユーザー入力からURL、scheme、host、portを作らない。Prod/UAT ALBの固定DNS名はコード側の有限な許可リストとSecrets Manager/AppConfigの検証済み設定の両方に照合する。絶対URL、`//host`、URLエンコードによるhost切替、リダイレクト先追随は禁止する。AppConfigには転送先URLを置かず、有限な`maskingPolicy`とroute flagだけを置く。

## 3. ヘッダー方針

| ヘッダー | Prod同期 | UAT非同期 |
|---|---|---|
| `Authorization` | Lambda①が256-bit以上のランダムBearerをProd verifier digestでconstant-time検証後、元headerを変更せずProdへ転送。Prod Service Bもdigestで再検証 | 破棄し、Lambda②がUAT relay専用Secretから付与 |
| `X-Mirror-Lease` | 受信時は破棄 | Lambda②が短期署名付きlease（groupId、sequence、leaseId、fenceToken、expiresAt）を付与。UAT Service Bは署名と`sequence=version+1`を検証後だけDB transactionへ進む |
| `Content-Type` | 許可 | 許可 |
| `Accept` | 許可 | 許可 |
| `Idempotency-Key` | 変更系routeではUUID v4を必須 | Lambda①でHMAC化したopaque keyを転送。Lambda②は再変換しない |
| `Idempotency-Replayed` | Prod Service Bの応答を透過 | UAT Service Bの応答を記録し、Lambda②が重複を識別 |
| `If-Match` / `ETag` | PUT/DELETEはProdの現在ETagをIf-Matchとして転送し、成功応答ETagを返す | Lambda①はProd成功ETagからsequenceを作る。SQS allowlist headerにIf-Matchを含め、Lambda②がUATへ転送。UAT Service BはDB versionを同一transactionで検証・更新 |
| `X-Request-ID` | Service Aがlogical operationごとに作る必須UUID v4。retryで再利用 | 同じ値をCorrelation IDとして保持し、opaque HMAC requestIdは別に作る |
| `X-Relay-Assertion` | Service A入力から削除。Lambda①がProd向けに60秒有効のHMAC署名を付与 | 破棄 |
| `Cookie`/`Set-Cookie` | 初期対象外 | 破棄 |
| `Host`/`X-Forwarded-*` | Relayが再構成 | 受信元由来は再構成 |
| その他 | allowlist外は破棄または仕様追加 | 原則破棄 |

## 4. 認証順序

Lambda①はマスキング・SQS登録より前に、本番Bearerの存在、形式、256-bit以上のランダム値に由来するdigestとのconstant-time比較を行う。Lambda①が持つのはBearerとして再利用できないSHA-256 verifier digestであり、実BearerはService AだけがSecrets Managerから取得する。失敗時は401/403を返し、本番転送・SQS登録・UAT転送を行わない。成功後はAuthorization headerを変更せず本番へ転送し、Prod Service Bも同じdigestで再検証する。Prodの401/403を受けた場合もUATへ送らない。ミラー対象はProdが有効ETagを伴う2xxを返した変更系routeに限り、業務エラーをSQSへ登録しない。

この検証はハンズオンの暫定Bearer方式である。実運用でJWT/JWKSやmTLSなどに変更する場合はLambda①のauth adapterと契約テストを変更する必要があり、AppConfigだけでは切替できない。

認証gateを通過した後は、Prod同期HTTP（最大5秒）とAppConfig cache/maskingの準備（100ms hard deadline）を並行実行する。両処理をhandler内でawaitし、Prodが2xxかつ有効ETagを返した場合だけ、Global PII latchと`MirrorCircuitState(PK=ROUTE53, SK=PRIMARY_RECOVERY)`をstrong readし、sequence台帳、SQS SendMessage、ENQUEUED確定を一つの250ms absolute deadlineで行う。`failoverGapGate=OPEN`、route-control state欠落/不正、`lastProbeAt`が150秒より古い、またはstate read失敗ならSQSへ送らずProd応答を返す。Prod 401/403/その他の失敗なら準備結果を破棄してenqueueしない。DynamoDB/SQS timeout、latch読取失敗、deadline超過は本番応答を返しUAT連携をskipする。AWS SDK retryは1回に固定し、AbortSignal後もPromiseがsettleするまでawaitする。handler終了後に残るpromiseやfire-and-forgetは禁止する。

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

設定更新は実行Roleから分離したAppConfig writer Roleだけに許可し、変更requestの承認、CloudTrail監査、JSON Schema検証、version固定を必須とする。緊急停止は承認済みoperator workflowから再デプロイなしで変更できる。Lambda①/②はAppConfig Data PlaneをAWS IAM認証付きTLSで取得し、取得失敗、schema/version/期限検証失敗時はfail-closedとし、last-known-goodを実行に使わない。独自artifact署名検証は設計・要件に含めない。Lambda①の実装はroute templateとmasking policy IDを有限集合で検証し、未知のID、URL、正規表現、スクリプトを拒否する。

### Route照合と正規化

1. API Gatewayのraw pathを一度だけpercent-decodeし、二重encoding、NUL、制御文字、曖昧なdot segment、末尾slashの不一致を拒否する。
2. canonical pathとHTTP methodを作り、固定のroute templateを最長一致で照合する。
3. path parameterは`[A-Za-z0-9_-]{1,64}`だけを許可し、queryはrouteごとのallowlistで非PII項目だけを受け付ける。
   `GET /users`では`limit`（1〜100の十進整数）と`after`（Prod UUID v4）のみを許可し、値と重複を検証してProdへ転送する。一覧はミラー対象外。固定Service Aのページ取得と直接/Relay間の応答互換性をPhase 3の契約試験で確認する。
4. AppConfig未登録routeは「ミラーしないが本番へ送る」対象になり得る。ただし、本番へ送れるroute自体はService B共通コードの有限な`prodRouteAllowlist`に事前登録し、method/path/queryの非PII契約を満たすものだけとする。allowlist外、曖昧なencoding、許可外query、重複queryは本番へも送らず400/404とする。直接Failover時のService Bも同じallowlistと検証を使うため、任意のPII path/queryがALB access logへ到達しない。

変更系のミラー対象route（POST/PUT/DELETE）は、Service Aが生成したUUID v4形式の`Idempotency-Key`を必須とする。PUT/DELETEは通常の楽観ロック契約としてProdから取得した`ETag`を`If-Match`で送る。Service Aの初期API契約とOpenAPI 3.1を[Service B API契約](../api/service-b-contract.md)に定義し、直接連携の試験前に実装してそのdigestをfreeze manifestへ記録する。これはAPIの業務契約であり、凍結後にミラーリング目的でService Aを変更しない。`X-Request-ID`はService Aが論理操作ごとに生成するUUID v4の必須headerであり、retryで再利用する。欠落・不正形式の`Idempotency-Key`または`X-Request-ID`はRelayとService Bの双方で400とし、SQSへ送らない。Relayはrequest IDを代替生成しない。pathのresource IDはPIIではないUUID v4またはroute固有に承認された非PII opaque値だけを許可し、名前・メールアドレスなどをIDに使うrouteはミラー対象外とする。SQSに保存するIDはHMAC-SHA-256のhex値へ変換し、raw入力を保存しない。`resourceKey`は32文字のHMAC hex値（128 bit）に固定し、SQSの64文字制限を満たす。Lambda②はUAT HTTP接続直前にも`uatForwardingEnabled`、緊急kill switch、UAT tokenの有効性を再確認する。すでに確立したHTTP接続を完全中断できないため、緊急停止はUAT ALB側のSG拒否またはtoken revokeを先行する。

本番Failover時はService B自身がProd client-token-digestで認証を再検証する。Lambda①が認証済みであることを信頼するだけの実装は禁止する。Relay経路と直接ALB経路で、Service Aが送るBearer、必須Idempotency-Key、認証、route/schema/statusの契約を共通化する。

## 6. レスポンス変換

Lambda①はProdのstatus、許可response header（`Content-Type`、`ETag`、`Idempotency-Replayed`、承認済み業務header）、bodyをサービスAへ返す。UATのresponseはサービスAへ混ぜない。ログにはstatus、分類、durationだけを記録し、response bodyを記録しない。
