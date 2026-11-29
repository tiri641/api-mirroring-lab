# Service B API契約（v1）

Phase 1でService Aの直接連携を作る前に採用し、直接連携のベースライン確認後に契約digestとともに固定する。ここに記す`ETag`/`If-Match`は通常のCRUDの楽観ロック契約であり、中継・UAT・ミラーリングの実装をService Aへ追加するものではない。

公開Prod契約のmachine-readable sourceは[OpenAPI 3.1](./service-b-v1.openapi.yaml)。ProdとService AはUUID v4のresource IDを使う。UATは同じ業務契約を実装し、内部の署名済み`X-Mirror-Lease`がある場合だけ32桁opaque resource IDと64桁opaque Idempotency-Keyを追加で受け付ける。

## 認証・共通ヘッダー

- 全業務APIは`Authorization: Bearer <token>`を要求する。Service AはProd client Bearerを使用する。Prod/UATは環境別のSHA-256 verifierで検証する。
- Service Aは変更系APIごとにUUID v4の`Idempotency-Key`を付け、同一操作のHTTP retryでは再利用する。ProdはUUID v4 keyを保存する。RelayはUAT message用にkeyをHMAC化し、Lambda②はopaque値をそのまま転送する。UAT Service Bは署名済み`X-Mirror-Lease`が有効な場合だけ64桁hexのopaque keyを受け付ける。直接のService A形式のkeyと内部opaque keyを混同しない。同一key・同一request hashは保存済み結果を返し、異なるhashは409。
- `X-Request-ID`はService Aが生成する必須UUID v4。論理操作のHTTP retryでは同一値を再利用する。Relay経由では同値をProd Service Bへ転送する。これをCorrelation IDとして各環境のstructured logへ記録する。
- Prodのpath/body user IDはUUID v4。氏名、メールアドレスなどのPIIをIDに使わない。UATは有効なmirror leaseがある場合だけ小文字hex 32桁のopaque IDを許可する。
- `X-Mirror-Lease`はUAT転送時にLambda②または承認済みLambda④が付与する内部ヘッダーであり、Service Aから受け付けない。Service B共通コードはProdで拒否し、UATで署名・期限・sequenceを検証する。UATでopaque resource ID/Idempotency-Keyを受け付ける条件もこの検証済みleaseとする。
- Prodの公開IDはUUID v4のみである。UATの小文字hex 32桁resource IDはこのOpenAPIの公開`UserIdValue`へ含めず、有効な`X-Mirror-Lease`付き内部要求だけで受け付ける。UAT phoneも有効lease時だけ`m_[a-z2-7]{26}`（HMAC-SHA-256先頭128bitのBase32、合計28文字）を不透明な合成値として受け付け、Prodのphone契約は変更しない。
- `X-Relay-Assertion`はLambda①がProd向けにのみ付与する内部HMAC署名ヘッダーであり、Service A入力から必ず削除する。`method|canonicalPath|X-Request-ID|expiresAt|SHA256(canonicalBody)`を`prod/service-b/relay-assertion-key`で署名し、60秒以内の有効期限を持たせる。Prod Service Bはsignature/expiry/request bindingを検証できた場合だけ`ingressPath=relay`と記録する。headerなしは`direct`、不正headerは値を記録せず`invalidRelayAssertion`として記録する。これは経路分類用でありAPI認証の代替ではない。
- 変更API成功応答には`Idempotency-Replayed: false`、保存済み結果の再生には`Idempotency-Replayed: true`を返す。Lambda①はProd responseを透過し、Lambda②はこのheaderを重複検知に使う。どちらもPIIを含まない。

## リソース版数

- 新規作成の`POST /users`は初版`1`を割り当て、成功応答に`ETag: "user-v1"`を返す。
- 単一リソース取得の`GET /users/{id}`は現在の版数を同じ形式のETagで返す。`GET /users`は各要素に`version`を含める。
- `PUT /users/{id}`と`DELETE /users/{id}`は`If-Match: "user-vN"`を必須とする。DBトランザクションで現在版数Nとの一致を検査する。一致時だけ更新・削除を確定し、次版N+1を成功応答のETagに返す。版数不一致は412で業務変更を行わない。
- DELETEは削除transactionで次版を確定し、204応答に`ETag: "user-vN+1"`を付ける。PIIを持つuser rowは削除するが、同じIDの再作成とversion巻戻りを防ぐ非PII tombstoneは保持する。
- Prod/UATとも同じETag形式と版数規則を使う。Prodの更新応答が成立したresource versionを、Lambda①がSQSの`sequence`として設定する。`sequence`はService Aの独自ヘッダーやbody fieldではない。

## API一覧

| Method / path | Request | Success | Mirror |
|---|---|---|---|
| `POST /users` | UUID `id`とuser body、`Idempotency-Key` | 201、`{"id":"<uuid>","version":1}`、ETag、Idempotency-Replayed | 成功時のみ。sequence=1 |
| `GET /users` | 任意の`limit`（1〜100、既定100）と`after`（直前ページの`nextCursor`） | 200、`items`（各要素に`version`）と`nextCursor`（続きがなければnull） | 対象外 |
| `GET /users/{id}` | なし | 200、user、`ETag: "user-vN"` | 対象外 |
| `PUT /users/{id}` | 完全なuser body（body.idはpath idと完全一致）、`If-Match`、`Idempotency-Key` | 200、`{"id":"<resource-id>","version":N+1}`、ETag、Idempotency-Replayed。body.idとpath id不一致は422 | 成功時のみ。sequence=N+1 |
| `DELETE /users/{id}` | `If-Match`、`Idempotency-Key` | 204、ETag、Idempotency-Replayed | 成功時のみ。sequence=N+1 |
| `GET /health` | なし | 200、side-effect-free readiness | 対象外 |

Lambda①はProdの成功statusと有効なETagを確認した変更要求だけをSQSへ登録する。401/403/412/その他の失敗応答はUATへ送らない。認証済みのHTTPエラーをUATで検証する場合は、版数を進めない独立した非順序routeとして明示的に承認する。

一覧はUUIDのバイト順で、`after`より大きいIDを最大`limit`件返す。`nextCursor`がnullになるまでページを取得する。重複・未知のquery、範囲外または不正な値は400とする。ページ間は一貫したDB snapshotではなく、同時変更により取得順より前へ追加された行は今回の走査に含まれない場合がある。100件上限は各fieldの最大長とJSONエスケープを含めても2 MiB応答上限内に収めるためである。文字列の長さはUnicodeコードポイント数で判定する。

変更APIの成功応答と冪等性再生応答は、PIIを含めず`id`、`version`、status、ETag、`Idempotency-Replayed`だけを返す。業務データの表示はGET APIで行う。これにより60日以上保持するIdempotency recordへname/email/phone/addressを複製しない。同一key/hashの再送は初回のstatus、resource ID、version、ETagを再構成して返す。異なるrequest hashでの同一key再利用だけを409とする。

Idempotency request hashはProd/UATの各Service Bが環境固有keyでHMACする。入力は大文字method、route template、canonical path resource ID、許可queryのkey/valueをkey順にした列、`Content-Type`、存在する場合の`If-Match`、RFC 8785 JSON Canonicalization Schemeで正規化したJSON bodyとする。各要素をUTF-8 length-prefixで連結して曖昧な連結を避ける。Authorization、Idempotency-Key、X-Request-ID、X-Relay-Assertion、X-Mirror-Lease、hop-by-hop headerはhashから除外する。同一keyで同じcanonical入力は同じ環境内request hashとなり、`If-Match`やbodyが変われば409となる。HashはDB内比較専用でログ/APIへ出さず、`prod/service-b/idempotency-hash-key` / `uat/service-b/idempotency-hash-key`でHMAC-SHA-256を行う。Relayのmask後にProd/UAT間で同じhashになることは要求しない。

## 契約の固定と検証

契約テストはmethod/path、request/response schema、status、認証、ETag、If-Match、同一版数への同時更新のうち一つだけが成功し残りが412となることを検証する。freeze manifestにはこの文書のdigestを記録し、Service Aのsource freeze manifestとは別に契約digestの変更を検知する。TC-007では同一resourceのLambda①完了順を逆転させる競合を含め、UATへ連続版数の順序で到達するか、順序を確定できない場合はenqueueを止めてProd応答を継続することを確認する。
