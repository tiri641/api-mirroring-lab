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
  IDEMPOTENCY_KEYS {
    text key PK
    text method
    text route_template
    text request_hash
    integer outcome_status
    text outcome_digest
    timestamptz created_at
    timestamptz completed_at
  }
```

`users.id`はProdのUUIDとUATのHMAC IDを同じコードで扱えるようtext型とする。変更系APIの`Idempotency-Key`は必須で、Prod/UATの両方で形式とrequest hashを検証する。`email`は業務要件に応じてunique indexを追加するが、マスキング後の値の衝突 policyを先にテストする。`updated_at`は更新時に必ず更新する。

## トランザクション

1. `BEGIN`。
2. `idempotency_keys`へ`key`とrequest hashをinsert。
3. 重複時はhash比較し、同一なら保存済み outcomeを返す。異なる場合は409。
4. 新規ならusersのINSERT/UPDATE/DELETEを実行。
5. outcomeを保存して`COMMIT`。
6. 接続断・DBエラー・lock timeoutは`ROLLBACK`を確認し、結果不明を成功扱いしない。

## 制約・インデックス・運用

- Primary Key: `users.id`, `idempotency_keys.key`
- Index候補: `users.updated_at`, 検索要件がある場合のemail（Prod/UATで同じmigration）
- DB roleはmigration ownerとruntime app roleを分離する。
- SSL必須、statement/lock/idle transaction timeoutを設定する。
- MigrationはExpand/Contract。削除DDL、全件更新、長時間lockを伴う変更は承認・backup・rollback手順なしに実行しない。
- RDSは`PubliclyAccessible=false`、2AZ subnet group、環境別SG、保存/backup暗号化。
