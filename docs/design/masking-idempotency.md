# マスキング・冪等性設計

## 1. マスキング原則

- SQSへ入れるのはマスキング済みのメッセージだけ。
- HMAC-SHA-256で決定的変換する。キーはSecrets Manager、環境ごとに分離し、メッセージへ入れない。
- 入力の正規化、field path、policy version、key versionを固定する。同じ入力は同じ値になる。
- 決定的マスキングは完全匿名化ではない。低エントロピー値は辞書攻撃・相関推定の対象になり得るため、用途とリスクを文書化する。
- 未知route、未知のPII field、型変換失敗、JSON parse失敗、サイズ超過はUAT転送を止める。生入力はログ・DLQへ保存しない。
- `Idempotency-Key`と`X-Request-ID`はUUID v4だけを受け付け、path/body/query/headerに入る外部IDは許可された形式を検証する。SQSへ保存するIDはHMAC-SHA-256のhex値または固定prefix付きのopaque値に変換し、raw入力を保存しない。

## 2. 変換例

| 対象 | 変換例 | 備考 |
|---|---|---|
| `name` | `masked_name_<hmac16>` | 文字種に依存するバリデーションはUAT契約で確認 |
| `email` | `u_<hmac16>@masked.invalid` | RFC形式を維持 |
| `phone` | `+81` + HMAC由来の数字列 | 電話番号形式が必要な場合のpolicy |
| `address` | `masked_address_<hmac16>` | 原文を保存しない |
| user/external ID | `usr_<hmac64>` | path/body/queryで同じ正規化 |
| Authorization | 削除 | Lambda②がUAT専用Secretを付与 |
| URL query/path | policyで指定されたparameterだけHMAC | 個人情報を含むURLをログ出力しない |

JSON bodyは許可されたJSON Pointerの集合に対してのみ変換する。HTTPバイナリ・multipartは初期対象外。エラーメッセージはメッセージへ入れず、`errorType`だけをログへ記録する。

## 3. resource key / MessageGroupId

POST作成時は、ハンズオンAPIでクライアント生成の`id`を必須にする。PUT/DELETEはpath `id`を正規化してHMACする。Group IDは`resource:<masked-id>`とし、IDがない場合は安定したHMAC済みIdempotency Keyへフォールバックする。route単位の固定Groupは順序を偽装するため採用せず、順序キーがないリクエストはミラー対象外として理由を記録する。Group/Dedup IDは128文字未満、実装上64文字以内に制限する。

Service Aの送信順序をLambda①の並行実行は保証しない。サービスAが同一resourceを並行送信した場合、FIFOはキュー到着順を維持するだけで業務上の発生順を復元しない。今回のハンズオンでは`sequence`をService Aが付与できる場合だけ順序検証を行い、付与できない場合はPF-003を「SQS到着順の維持」として扱う。厳密な業務順序は上流逐次化またはsequence/optimistic lockingの追加が必要である。

## 4. UAT DB冪等性

```sql
CREATE TABLE idempotency_keys (
  key text PRIMARY KEY,
  method text NOT NULL,
  route_template text NOT NULL,
  request_hash text NOT NULL,
  outcome_status integer,
  outcome_digest text,
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz
);

CREATE TABLE users (
  id text PRIMARY KEY,
  name text NOT NULL,
  email text NOT NULL,
  phone text NOT NULL,
  address text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
```

同一トランザクションでIdempotency Keyをinsertし、初回だけusersの業務処理を行う。重複時はrequest hashが同一なら保存済み結果を返し、異なる場合は409とする。トランザクションがrollbackした場合はkeyも確定しない。DB接続断で結果が不明な場合は自動再実行せず、キーとDB状態を調査してから再送する。

## 5. Migration

Phase 1からSQL migrationをバージョン管理する。Expand（nullable/新テーブル）→アプリ切替→Contract（不要列削除）の順で、旧アプリと新スキーマが共存できる期間を設ける。破壊的migrationは承認とbackup/restore試験なしに実行しない。
