# マスキング・冪等性設計

## 1. マスキング原則

- SQSへ入れるのはマスキング済みのメッセージだけ。
- HMAC-SHA-256で決定的変換する。キーはSecrets Manager、環境ごとに分離し、メッセージへ入れない。
- 入力の正規化、field path、policy version、key versionを固定する。同じ入力は同じ値になる。
- 決定的マスキングは完全匿名化ではない。低エントロピー値は辞書攻撃・相関推定の対象になり得るため、用途とリスクを文書化する。
- 未知route、未知のPII field、型変換失敗、JSON parse失敗、サイズ超過はUAT転送を止める。生入力はログ・DLQへ保存しない。
- 変更系のミラー対象routeは`Idempotency-Key`を必須とし、Service AがUUID v4を生成する。RelayとService Bの双方で形式を検証し、欠落・不正形式は400としてSQSへ登録しない。`X-Request-ID`もUUID v4だけを受け付け、未指定時はサーバー生成する。SQSへ保存するIDはHMAC-SHA-256のhex値へ変換し、raw入力を保存しない。path IDはUUID v4または承認済みの非PII opaque値に限定し、PIIを含むpathをミラー対象にしない。

## 2. 変換例

| 対象 | 変換例 | 備考 |
|---|---|---|
| `name` | `masked_name_<hmac32>` | 文字種に依存するバリデーションはUAT契約で確認 |
| `email` | `u_<hmac32>@masked.invalid` | RFC形式を維持 |
| `phone` | `+81` + HMAC由来の数字列 | 電話番号形式が必要な場合のpolicy |
| `address` | `masked_address_<hmac16>` | 原文を保存しない |
| user/external ID | `hmac32` | path/body/queryで同じ正規化。表示用prefixは付けない |
| Authorization | 削除 | Lambda②がUAT専用Secretを付与 |
| URL query/path | policyで指定されたparameterだけHMAC | 個人情報を含むURLをログ出力しない |

JSON bodyは許可されたJSON Pointerの集合に対してのみ変換する。HMAC inputには`policyVersion|fieldPath|normalizedValue`を含め、異なるfield間で同じ入力が同じ値にならないようdomain separationする。HTTPバイナリ・multipartは初期対象外。エラーメッセージはメッセージへ入れず、`errorType`だけをログへ記録する。

## 3. resource key / MessageGroupId

POST作成時は、ハンズオンAPIでクライアント生成のUUID v4 `id`と`Idempotency-Key`を必須にする。PUT/DELETEはpath `id`と`Idempotency-Key`を検証してからHMACする。MessageGroupIdはresource ID由来の32文字HMAC hexだけとし、IDがない・PIIを含む・形式不正のリクエストはミラー対象外として理由を記録する。表示用prefixや`resource:`は付けないため、SQS上限と実装制限の双方を満たす。MessageGroupIdのHMACにはマスキング用とは別の`mirroring/group-key`を使い、キーをローテーションする場合は14日保持期間とqueue drain完了後にのみ行う。in-flight messageがある間のgroup key変更は禁止する。

Service Aの送信順序をLambda①の並行実行は保証しない。業務順序を要求するrouteではService Aが単調増加の`sequence`を付与し、UATがDB transaction内で前回sequenceを検証する。欠番・逆順は業務処理を行わず再送待ちとして記録する。Lambda②はUAT I/Oより前に`MirrorGroupBlocks`（PK=`groupId`、状態、先行requestId、processingRequestId、leaseId、fenceToken、leaseUntil、failureType、blockedAt、releasedAt、releaseAuditId、manualReplayCount、groupReplayRound、failureDeliveryState、TTL、GSI1PK=`state`、GSI1SK=`leaseUntil`）を強整合性で参照・条件付き更新する。最初のDynamoDB操作で`leaseId`を生成し、`attribute_not_exists(leaseId) OR leaseUntil < now-10s`を条件にfenceTokenを単調増加させる。UAT呼出し、ACK、解除はすべて`groupId + leaseId + fenceToken`の条件付き更新が一致した場合だけ実行する。期限切れleaseを取得できない二重実行はUATを呼ばず、元メッセージを保持する。processing leaseは45秒、Lambda②のtimeoutは30秒、Lambda③のstale lease guardは15秒間隔とし、clock skew 10秒を安全余裕として最大60秒以内にstale Groupをblockedにする。processing leaseが期限切れなら直ちにblockedへ遷移し、blocked中はUATを呼ばず`blockedGroup=true`のfailure recordへ保全する。永久失敗/結果不明を検知したら条件付きPutでGroupをblockedにしてからfailure queueへ送信し、状態保存またはfailure queue送信が確認できない場合はACKしない。予期しないhandler error/timeoutでleaseが残った場合も、Lambda③のstale lease guardがGSIをQueryして対象Groupをblockedにし、対象ESMをDisabledにして次のGroup処理を止める。手動再送で先行メッセージが成功し、監査記録付きでblocked状態を解除した後に後続を低速再開する。1メッセージあたりのmanual replayは最大3回、Groupの再開ラウンドは最大3回とし、超過時は停止・エスカレーションする。sequence契約を付与できないrouteはミラー対象外にするか、受入条件を「SQS到着順」と明示して承認を取り直す。FIFOだけで業務発生順を保証したことにしない。

`MirrorGroupBlocks`はDynamoDBオンデマンド、暗号化を採用する。Phase 0の低コストラボではPITRを無効化し、HA/実運用プロファイルで有効化する場合は容量・PITR・バックアップを別見積する。TTLはblocked解除後14日で監査参照を終える。Lambda②はGetItem/PutItem/UpdateItemだけを使い、任意のGroupをoperatorが直接解除できないよう、承認済みの再送ワークフローが`releaseAuditId`を付与した条件付きUpdateだけを許可する。DynamoDB Gateway EndpointをCommon VPCへ追加し、NATは使わない。HMAC key rotationでは、既存resourceの論理IDを旧versionで再解決できる期間を保ち、Group keyの変更はqueue drain後だけにする。新旧versionでresource/groupが分裂する切替えは行わず、移行完了を確認できない場合はrotationを中止する。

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

同一トランザクションでIdempotency Keyをinsertし、初回だけusersの業務処理を行う。SQSの`idempotencyKeyVersion`は`mirroring/idempotency/key`のversionに対応し、現行versionと14日保持中の旧versionを同じ論理キーへ解決する。旧versionの保持期間を過ぎたメッセージは自動再送せず、手動再送前に再マスク/再キー化の承認を要求する。重複時はrequest hashが同一なら保存済み結果を返し、異なる場合は409とする。トランザクションがrollbackした場合はkeyも確定しない。DB接続断で結果が不明な場合は自動再実行せず、キーとDB状態を調査してから再送する。

## 5. Migration

Phase 1からSQL migrationをバージョン管理する。Expand（nullable/新テーブル）→アプリ切替→Contract（不要列削除）の順で、旧アプリと新スキーマが共存できる期間を設ける。破壊的migrationは承認とbackup/restore試験なしに実行しない。
