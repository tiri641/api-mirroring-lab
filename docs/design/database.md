# PostgreSQL設計

## Prod/UATの分離

ProdとUATは同一スキーマ定義・同一アプリケーションコードを使うが、RDSインスタンス、DB subnet group、Secret、Security Group、接続文字列は分離する。UATのマスキング済みデータがProdへ到達する経路は作らない。

## スキーマ

```mermaid
erDiagram
  USERS {
    text id PK
    text name
    text email
    text phone
    text address
    timestamptz created_at
    timestamptz updated_at
  }
  USER_RESOURCE_VERSIONS {
    text id PK
    bigint version
    boolean deleted
    timestamptz updated_at
  }
  IDEMPOTENCY_KEYS {
    text key PK
    text method
    text route_template
    text request_hash
    text resource_id
    integer outcome_status
    bigint outcome_version
    text outcome_digest
    uuid correlation_id
    text ingress_path
    timestamptz created_at
    timestamptz completed_at
  }
```

`users.id`と`user_resource_versions.id`はProdのUUID、UATのHMAC IDを同じコードで扱えるようtext型とする。`user_resource_versions.version bigint NOT NULL CHECK (version > 0)`は新規登録時1、更新・削除成功ごとに単調増加し、ProdのETag/If-MatchとUATの順序検証に使う。`deleted` tombstoneはversionと非PII IDだけを保持し、PIIを含む`users`行はDELETE時に物理削除する。同一IDの再作成は禁止し、versionを1へ巻き戻さない。変更系APIの`Idempotency-Key`は必須で、Prod/UATの両方で形式とrequest hashを検証する。Prodは各変更のopaque Idempotency-Key、UUID `correlation_id`、Relay Assertion検証結果から得た`ingress_path` (`relay`/`direct`)、完了versionをidempotency rowへ業務更新と同一transactionで保存する。これによりfailover期間の確定Prod mutation集合をDBから列挙できる。request body、response body、PIIは保存しない。これはOutboxや再送queueではなく、冪等性と完全性照合に使うtransactional metadataである。`email`は業務要件に応じてunique indexを追加するが、マスキング後の値の衝突policyを先にテストする。`updated_at`は更新時に必ず更新する。

## トランザクション

1. `BEGIN`。
2. `idempotency_keys`へopaque key、request hash、resource IDをinsertする。resource IDはUUIDまたはUAT HMAC値であり、PIIを含めない。
3. 重複時はhash比較し、同一なら保存済みstatus/resource ID/versionからPIIを含まない最小outcomeとETagを再構成する。異なる場合は409。
4. 新規ならusersのINSERT/UPDATE/DELETEと`user_resource_versions`の更新を実行する。UPDATE/DELETEはresource versionが`If-Match`と一致し、`deleted=false`である場合だけ確定する。DELETEはPII user rowを物理削除し、同じtransactionでtombstoneを`version+1, deleted=true`にする。UATは同一transactionでmessage sequenceが`current version+1`であることも検査する。
5. outcomeを保存して`COMMIT`。
6. 接続断・DBエラー・lock timeoutは`ROLLBACK`を確認し、結果不明を成功扱いしない。

## 制約・インデックス・運用

- Primary Key: `users.id`, `user_resource_versions.id`, `idempotency_keys.key`
- `user_resource_versions.version > 0` CHECK、楽観ロック用の更新条件。UATのIdempotency Key登録、版数検査、業務変更、版数/tombstone更新は同一PostgreSQL transaction。
- `idempotency_keys`はrequest hash、status、opaque resource ID、version/digest、UUID Correlation ID、`ingress_path`だけを保持し、response bodyやPIIを保存しない。通常時は最低90日保持する。failover gap gateまたはGlobal UAT pauseがOPENの間は照合対象Prod idempotency rowの削除を停止し、close後90日まで保持する。実装時はDB lifecycle/cleanupでretention holdを保証する。行を削除した後のIdempotency-Key再利用はAPI契約上保証しない。
- Index候補: `users.updated_at`, 検索要件がある場合のemail（Prod/UATで同じmigration）
- DB roleはmigration ownerとruntime app roleを分離する。
- SSL必須、statement/lock/idle transaction timeoutを設定する。
- MigrationはExpand/Contract。削除DDL、全件更新、長時間lockを伴う変更は承認・backup・rollback手順なしに実行しない。
- RDSは`PubliclyAccessible=false`、2AZ subnet group、環境別SG、保存/backup暗号化。
