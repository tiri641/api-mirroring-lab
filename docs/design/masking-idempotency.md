# マスキング・冪等性設計

## 1. マスキング原則

- SQSへ入れるのはマスキング済みのメッセージだけ。
- HMAC-SHA-256で決定的変換する。キーはSecrets Manager、環境ごとに分離し、メッセージへ入れない。
- 入力の正規化、canonical semantic field ID、field transform version、key epochを固定する。同じ論理フィールドと入力なら同じ値になる。
- 決定的マスキングは完全匿名化ではない。低エントロピー値は辞書攻撃・相関推定の対象になり得るため、用途とリスクを文書化する。
- 未知route、未知のPII field、型変換失敗、JSON parse失敗、サイズ超過はUAT転送を止める。生入力はログ・DLQへ保存しない。
- 変更系routeの`Idempotency-Key`はService AがUUID v4で生成する。RelayとProd Service BはUUID v4を検証し、RelayはUAT message用にHMAC-SHA-256 hexへ変換する。Lambda②はopaque keyを再変換せず、UAT Service Bは有効な署名済み`X-Mirror-Lease`がある場合だけ64桁hexを受け付ける。raw keyはSQSへ保存しない。`X-Request-ID`もService Aが必須送信するUUID v4であり、同一logical operationのretryで再利用する。Relayは欠落時に代替生成せず、400を返してミラーを行わない。UAT Service Bは有効なmirror leaseがある場合、ProdのUUID IDに代えて小文字hex 32桁のopaque user IDを受け付ける。ProdとService AのID形式はUUID v4のまま。PIIを含むpathはミラー対象にしない。

## 2. 変換例

| 対象 | 変換例 | 備考 |
|---|---|---|
| `name` | `masked_name_<hmac32>` | 文字種に依存するバリデーションはUAT契約で確認 |
| `email` | `u_<hmac32>@masked.invalid` | RFC形式を維持 |
| `phone` | `m_` + HMAC-SHA-256先頭16byteのRFC 4648 Base32小文字・paddingなし | 26文字の符号部が128bitを保持し、prefix込み28文字。UAT lease付き内部入力だけ不透明文字列として受け付け、実電話番号書式へ正規化しない |
| `address` | `masked_address_<hmac32>` | 原文を保存しない。少なくとも128 bitを保持 |
| user/external ID | `hmac32` | path/body/queryで同じ正規化。表示用prefixは付けない |
| Authorization | 削除 | Lambda②がUAT専用Secretを付与 |
| URL query/path | policyで指定されたparameterだけHMAC | 個人情報を含むURLをログ出力しない |

`phone`は電話番号の書式を維持する対象ではなく、正規化済み入力とcanonical semantic field IDから作るHMAC-SHA-256の先頭16byte（128bit）をRFC 4648 Base32小文字・paddingなしで符号化し、`m_`を付ける。符号部26文字、全体28文字で32文字以下に収まる。Prod APIのphone入力契約は変えず、UAT Service Bは有効な`X-Mirror-Lease`がある場合だけこの値を最大32文字の不透明な合成文字列として受け付ける。UATではSMS等の外部副作用を無効化する。

JSON bodyは許可されたJSON Pointerの集合に対してのみ変換する。各pointerをroute policyとは独立したcanonical semantic field ID（例:`user.id`、`user.email`）へ対応付ける。HMAC inputは`fieldTransformId|fieldTransformVersion|semanticFieldId|normalizedValue`とし、`policyId`を含めない。したがって`user-create`、`user-update`、`user-delete`の各routeで同一user IDを使っても同じ値になり、path/bodyのID参照も一致する。用途の違うIDは別semantic field IDとなる。同じHMAC keyで同一入力が複数field間で相関しない。HTTPバイナリ・multipartは初期対象外。エラーメッセージはメッセージへ入れず、`errorType`だけをログへ記録する。

## 3. resource key / MessageGroupId

POST作成時は、ハンズオンAPIでクライアント生成のUUID v4 `id`と`Idempotency-Key`を必須にする。PUT/DELETEはpath `id`、`If-Match`、`Idempotency-Key`を検証してからHMACする。MessageGroupIdはresource ID由来の32文字HMAC hexだけとし、IDがない・PIIを含む・形式不正のリクエストはミラー対象外として理由を記録する。表示用prefixや`resource:`は付けない。MessageGroupIdのHMACには専用secret `mirroring/group/key`を使う。

### sequenceの生成とService A契約

Service Aは業務契約の`If-Match`を通常のPUT/DELETEへ付け、Prod Service Bは成功応答で単調増加するETag `"user-vN"`を返す。Lambda①はこの成功ETagのNをSQS本文の正整数`sequence`として使う。Service Aへミラー専用のsequence header/bodyを追加しない。契約、同時更新時の412、ETagを[Service B API契約](../api/service-b-contract.md)に定義し、Phase 1の直接連携試験前にService AとService Bへ実装してfreeze manifestへ契約digestを記録する。freeze後に契約を変える必要が生じた場合、そのrouteはミラーを停止し、要件変更として扱う。

### 同一resourceのenqueue直列化

Lambda①はProd mutation前に`resourceKey`単位のDynamoDB control leaseを条件付き取得し、Prod応答・sequence登録・SQS SendMessage・high-water更新まで保持する。Lambda① timeoutは7秒、lease TTLは15秒、lease取得deadlineは100msとする。Prod同期HTTP（最大5秒）とAppConfig cache参照・mask準備を並行する。mirror準備が100msを超えた場合は当該mirrorを諦め、開始済みSDK requestをAbortしてsettleまで待つ。Prodが2xxと有効ETagを返した後は、Global emergency latchの強整合読み取り、sequence状態更新、SQS SendMessage、ENQUEUED確定を合わせて250msの絶対deadlineで実行する。SDKは`maxAttempts=1`とし、AbortSignal/接続timeoutを各呼出しへ渡す。deadline内に結果を確定できない場合は本番応答を継続し、SendMessage結果不明を`ENQUEUE_UNKNOWN`として扱う。リクエストhandler終了後に未完了Promiseを残さず、Abort後も結果を確定できない場合は`SEND_PENDING`を維持してconsumer gateとstale-lease監視へ委ねる。leaseを取れなくてもProd同期転送は続けるが、成功変更はUATへ送らずGroupをblockする。leaseを取得した要求は、成功ETagのsequenceが`lastEnqueuedSequence + 1`の場合だけSQSへ送る。sequence recordにはHMAC済みIdempotency-Keyとmasked-payload digestを条件付き保存し、状態を`PROD_ACCEPTED -> SEND_PENDING -> ENQUEUED`と進める。`SEND_PENDING`はSendMessage呼出し前に永続化し、SendMessage成功応答と`ENQUEUED`/`lastEnqueuedSequence`更新が確認された場合だけLambda②が処理対象にする。SendMessageの失敗が確定した場合は`ENQUEUE_FAILED`、結果不明または`SEND_PENDING`のまま実行が終了した場合は`ENQUEUE_UNKNOWN`としてGroupをblockし、再送で自動的にSendMessageを繰り返さない。Lambda②はsequence recordが`ENQUEUED`でないmessageをUATへ転送しない。同一Idempotency-Key・同一payloadの再送は既存状態を照合し、`ENQUEUED/PROCESSING/COMPLETE`なら重複enqueueせず、`SEND_PENDING/ENQUEUE_UNKNOWN`ならGroupをblockして運用照合へ送る。異なるkey/hashが同じsequenceを主張する場合もGroupをblockする。`MessageGroupId=resourceKey=groupId`であり、Prodの成功ETag版数とFIFO登録順をそろえる。

lease競合、control table timeout、sequence欠番、SQS送信結果不明の場合は、Prod同期要求を継続し本番応答を優先するが、その変更をUATへ送らず、masked failure recordを保存してGroupを`BLOCKED`にする。DynamoDBが利用不能でblock記録を保存できない場合もSQSへ送らず、後続のsequence gap検査でGroupをblockする。active holderは送信前にlease ownershipとGroup状態を条件付き確認する。Lambda①の実行上限7秒はlease TTL15秒より短く、実行終了後に古いholderが送信を続けない。Groupがblockedなら以後enqueueしない。これはUAT欠損を許容するfail-closed動作であり、順序を確定できない操作は手動復旧対象として記録する。正常な連続sequenceだけがFIFOへ到着し、順序を確定できない場合は後続を止める。

Route 53 failoverまたはroute-control state stale中のProd変更は、直接ALB経由ならLambda①/SQSを通らず、gate OPEN後にRelay経由ならLambda①がenqueueを抑止するため、いずれもProd ETagと`lastEnqueuedSequence`の差が生じる可能性がある。Lambda③はPrimary probe不健全時に`failoverGapGate=OPEN`を永続化してからPrimary unhealthy metricを出す。health-checker停止時はLambda①/②が`lastProbeAt`の150秒超過をstaleとして扱い、enqueueを止め、Lambda②はUAT I/OをせずMain ESMを停止する。手動DNS overrideも先にgateをOPENにする。DNSがPrimaryへ自動failbackしてもgateはOPENのままとする。最後の成功probe以降の全Prod mutationを`ingressPath`、Correlation ID、sequence/SQS/UAT outcomeで照合し、未転送変更が一件でもある、または有無を確定できない場合は全mirrorをpausedのまま保ち、既存queueを自動処理/削除せず、sequenceを飛ばして再開しない。別途承認されたUAT修復または照合で未転送変更なしを確認した場合だけ、二者承認・監査付きでgateを閉じる。自動データ再同期は対象外であり、修復手順が承認・実施されない場合はUAT mirror停止を継続する。

### MirrorGroupBlocksとUAT lease

各sequence ledgerには`httpAttemptSlotsConsumed`（0〜4）を永続保持し、SQS payloadとは別の属性とする。Lambda②はUATへの各HTTP要求直前にprocessing lease/fencing tokenと`counter < 4`を条件に1枠を原子的に予約する。予約結果が不明なら送信せず強整合readで回復する。Lambda crash後に枠を返さないため、HTTP結果不明やSQS redeliveryをまたいでUAT要求は合計4回以下になる。4枠消費後はfailure record永続化のみを再試行し、通常consumerはUATを再度呼ばない。手動replayは別の明示的なoperator予算であり、通常slotを暗黙にresetしない。

`MirrorGroupBlocks`はresource control (`PK=groupId, SK=CONTROL`) とper-sequence record (`SK=sequence`)を持つ。control rowは`lastEnqueuedSequence`、`lastCompletedSequence`、`enqueueLeaseId`、`leaseUntil`、`state`、`blockedAt`、`releaseAuditId`に加え、`manualReplayRoundsConsumed`（新規作成時は数値0。既存行の欠落は未検証として停止）、現在の`recoveryId`、対象failureRecordId/sequence、operator actor/changeId、回復状態を持ち、resourceが存在する間TTLを設定しない。期限付き`PROCESSING` control rowだけに`GSI1PK=lease#<00..15>`（groupIdのHMAC先頭nibble）、`GSI1SK=leaseUntilEpochMs`を設定する。完了/解除時にGSI属性を削除する。Lambda⑤は毎分16 shardを期限範囲Queryし、結果は候補に限る。各base rowを強整合Getし、state/leaseUntilを再検証してから条件付き更新する。GSI eventual consistencyを確定判断に使わず、`Scan`もしない。per-sequence record (`SK=SEQ#<zero-padded-sequence>`)は`requestId`、HMAC済み`idempotencyKey`、masked `payloadDigest`、state、failureType、failureRecordId、sourceMessageIdを持ち、完了または解決後14日でTTL削除する。これにより長期間アイドル後も高水位値を失わない。UAT PostgreSQLのresource version/tombstoneが処理済みsequenceの業務上の正本であり、sequence検査とCRUDは同じDB transactionで行う。

Lambda②はUAT I/O前にGroupが`BLOCKED`でないこと、message sequence recordが`ENQUEUED`であること、sequenceが`lastCompletedSequence + 1`であることを強整合性で確認し、processing lease（35秒）を条件付き取得して状態を`PROCESSING`へ変える。`SEND_PENDING`を受けた場合はUAT I/Oを行わず、強整合性Getを最大500msだけ再試行する。なおpendingならvisibilityを30秒へ延長してbatch itemをfailedとして返す。2回目の受信でもpendingのままなら`ENQUEUE_UNKNOWN`としてGroupをblockし、masked failure recordへ隔離する。Main SQSの`maxReceiveCount=5`はHTTP試行数と独立する配信保護であり、DLQ到達後はLambda⑤ guardが最終保護となる。SQS FIFOが同一groupを逐次配送し、UATはversionを検証する。Lambda②のtimeoutは30秒。UATへ送る`X-Mirror-Lease`にはgroupId、sequence、leaseId、fenceToken、expiresAt、署名を含め、UAT Service Bは`uat/service-b/lease-signing-key`で検証してからDB transactionへ進む。UATは署名済みsequenceがresource version+1であることを同一transaction内で確認する。UAT成功応答または同じkey/hashの冪等性応答についてstatusと返却versionがsequenceに一致することを検証した後、Lambda②は条件付きでsequenceを`COMPLETE`、`lastCompletedSequence=sequence`へ更新しprocessing leaseを解放してからSQS成功応答する。DB処理後にDynamoDB更新が失敗した場合はACKしない。再配信ではUATのIdempotency recordとversionを照合し、既存業務効果を重複させず台帳を回復する。古いleaseによる書込みは期限とfence tokenで拒否する。SQS Event Source Mappingの`MaximumConcurrency`とLambda②の`ReservedConcurrency`は初期値2とし、single-AZ labではUAT ECS 1 task、DB pool最大2接続とする。HA profileではUAT ECSを2 AZ以上へ拡張する。実効RPSはUAT APIの処理時間とmessage group数に依存するため、この同時実行数をRPS上限とは扱わず、負荷試験で調整する。

### DLQ guard再実行とfailure delivery

DLQ guardの順序は (1) Lambda⑤がDynamoDB `MirrorCircuitState(PK=DLQ_GUARD, SK=LOCK)`を条件付き取得し、owner UUID、単調増加fencing token、120秒lease expiryを設定、(2) main ESMをDisabledにし、(3) Lambda②の既存実行が終了するまで新規UAT I/Oを許可せずquiesce状態を記録、(4) base rowの強整合状態を確認して処理する。sequenceが`ENQUEUED`/`PROCESSING`なら`BLOCKING -> BLOCKED_RECORDED`へ進める。すでに`COMPLETE`ならUATを再呼出しせず、その完了版数を保持したままGroupを`BLOCKED_RECORDED`にして監査対象へ隔離する。すでに`BLOCKED_RECORDED`なら同一failureRecordIdを再利用する。矛盾状態、sequence不一致、強整合読み取り失敗時は成功応答しない。(5) `MirrorFailureRecords`へmasked envelopeをPut-if-absentし、既存ならfailureRecordIdとpayload digestを照合、(6) failure queueへdeterministic `failureRecordId`でSendMessage、(7) 台帳状態を`pending -> sent -> sourceAckReady`へ条件付き更新する。Lambda⑤のtimeoutは90秒、ReservedConcurrency=4、DLQ ESM MaximumConcurrency=2とする。AWSの有効範囲に従い、DLQ source visibility timeoutは540秒以上とする。1分Schedulerのsweep最大2実行とDLQ ESM最大2実行を合わせて4枠を確保する。DynamoDB global guard lockでcritical sectionを直列化し、lock busy時のDLQ itemはACKせず再配信する。各呼出しは同じfailureRecordIdで冪等に再試行できる。SendMessage後・状態更新前のクラッシュでは重複failure messageがあり得るため、operator workflowは同IDをconditional claimして副作用を一度だけ実行する。`sourceAckReady`、ESM Disabled、Lambda②処理quiescedを確認できた場合だけDLQ event sourceへ成功応答し、それ以外はfailed itemとして保持する。

### 緊急PII停止と送信前検証

AppConfigは通常のroute・enqueue・forward設定に使うが、緊急遮断の唯一の制御にはしない。`MirrorCircuitState(PK=GLOBAL, SK=CONTROL)`に`piiEmergencyStop`と`updatedAt/changeId`を持たせる。Lambda①はenqueue対象ごとに、このlatchをキャッシュなしの強整合Getで確認し、読み取り失敗・期限超過・値不明ならSQS登録を行わない。Lambda②もUAT接続直前に`uatForwardingEnabled`と緊急latchを確認する。送信前Verifierは許可policyで保護対象として扱ったraw input値（body/path/query/header）の集合を、直列化済みmasked envelope全体に対して完全一致検索する。値が残っていれば当該送信を止め、raw値をログ/metricへ含めず`PiiLeakDetected=1` EMF metricを出し、DynamoDB latchを条件付きでOpenにする。これは許可policyに列挙された既知値に対する漏えい防止境界であり、未知PIIを判定する汎用DLPではない。DynamoDB更新失敗時も当該messageは送らず、Critical通知・operatorによるSQS queue policy DenyとUAT ingress拒否へ進む。AppConfigの最大60秒stalenessを緊急PII遮断へ適用しない。並行中のsendを原子的に取り消せる保証はなく、queue policy deny、Lambda②側の未キャッシュ確認、UAT ALB遮断を二次措置とする。

### TTL・キー更新

`MirrorGroupBlocks`はDynamoDB on-demand、暗号化を採用する。PITRは低コストlabで無効、HA/実運用で有効化時に別見積する。resource control rowはresource存在中は高水位を保持し、resource削除・全queue drain後も14日間保持してから削除する。per-sequence terminal recordはterminal化後14日でTTL削除する。HMAC/group/idempotency keyを稼働中に差し替えると、resource identity・UAT DB ID・冪等性キーが変わり得るため、Phase 0のラボではin-place rotationを禁止する。キーを変更する場合は全mirror queue/DLQ/failure queueとGroup recordを解決・drainし、UAT lab DB/idempotency recordsを破棄して新しいproject epochとして再作成する。実運用でデータを保持したまま鍵を更新するにはstable mapping/re-key機構が必要で、今回の対象外・要件変更とする。DynamoDB Gateway EndpointをCommon VPCへ追加し、NATは使わない。

## 4. UAT DB冪等性

```sql
CREATE TABLE idempotency_keys (
  key text PRIMARY KEY,
  method text NOT NULL,
  route_template text NOT NULL,
  request_hash text NOT NULL,
  resource_id text,
  outcome_status integer,
  outcome_version bigint,
  outcome_digest text,
  correlation_id uuid NOT NULL,
  ingress_path text NOT NULL CHECK (ingress_path IN ('relay', 'direct')),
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

同一トランザクションでIdempotency Keyをinsertし、初回だけ業務処理を行う。Prod/UATの各Service Bは受信表現のcanonical request hashを環境別HMAC keyで計算する。入力は大文字HTTP method、正規化route template、canonical path resource ID、許可queryのkey/valueをkey順に並べた列、`Content-Type`、`If-Match`（存在時）、RFC 8785 JSON Canonicalization Schemeで正規化したbodyとし、UTF-8長さprefix付き連結をHMAC-SHA-256する。Authorization、Idempotency-Key、X-Request-ID、X-Mirror-Lease、hop-by-hop headerは除外する。JSONでないbodyはミラー対象外とする。request hashはDB内比較専用でログ/APIには出さず、環境別の`prod/service-b/idempotency-hash-key`と`uat/service-b/idempotency-hash-key`で計算する。HMAC keyはproject epoch中固定のため、同一Idempotency-Keyは同じopaque keyになる。UAT DBのidempotency rowは最大手動再送期間を含む保持期間（60日以上）を設定し、その期間を過ぎたキー再利用はAPI契約上保証しない。重複時はrequest hashが同一なら保存済み結果を返し、異なる場合は409とする。トランザクションがrollbackした場合はkeyも確定しない。DB接続断で結果が不明な場合は自動再実行せず、キーとDB状態を調査してから再送する。

## Prod mutation audit for failover reconciliation

Prod Service BはIdempotency-Key、Correlation ID、Relay Assertionから判定したingressPath（relay/direct）、完了versionをidempotency rowへ業務更新と同じDB transactionで記録する。これはmutation完全性の照合用metadataであり、request/response bodyやPIIを含まず、Outboxや自動再送ではない。確定したmutation集合はProd DBから全件列挙できる。failover gap gateまたはGlobal UAT pauseがOPENの間は対象rowのcleanupを止め、gate close後90日まで保持する。証跡を全件照合できない場合はUAT mirrorを再開しない。

## 5. Migration

Phase 1からSQL migrationをバージョン管理する。Expand（nullable/新テーブル）→アプリ切替→Contract（不要列削除）の順で、旧アプリと新スキーマが共存できる期間を設ける。破壊的migrationは承認とbackup/restore試験なしに実行しない。
