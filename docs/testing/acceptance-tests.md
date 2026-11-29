# 受入テスト台帳（Phase 0設計版）

実施していないテストはすべて「未実施」。実際の結果・証跡は実行後に追記する。

個別の前提条件、手順、期待結果、実結果、状態、証跡、課題、改善案は、[個別テスト記録テンプレート](test-case-records.md)にTCごとに記録する。

| ID | 検証内容 | 要件 | 状態 | 証跡/課題 |
|---|---|---|---|---|
| TC-001 | 本番とUATへの正常API連携 | FR-001/FR-003/FR-004/FR-006/CT-001 | 未実施 | Phase 1でdirect CRUDを確認してService A freeze manifest/digestを記録後、Phase 4で同じService Aからrelay/UAT CRUDを確認 |
| TC-002 | 中継障害時5分以内復旧 | AV-001/FR-010 | 未実施 | freeze済みService A artifactから通常のUI/API呼出しを継続し、障害注入からその呼出しを通じた最初の認証付きHTTP 200までをRTOとする。既存keep-alive接続、接続失敗後の既存client動作、新規接続のDNS再解決を観測し、clientへ新しいretryを追加しない。連続3回200は別の安定確認。共通health pathが稼働するlab条件で実測し、body/ID/tokenは保存しない |
| TC-003 | UAT障害時本番継続 | FR-004/AV-003 | 未実施 | Phase 8。UAT停止、ESM guard、UAT ALB拒否でもProd継続 |
| TC-004 | 本番p95増加 | PF-001 | 未実施 | 2分warm-up後、direct baseline、relay mirror無効、mirror有効の通常UAT、UAT遅延、queue滞留、UAT停止を各1,000 request以上同一payload/負荷で比較。各runのProd p50/p95/p99/平均/throughput/error rateを記録し、同期Prod HTTP転送時間とSQS enqueue待ち時間を個別に収集してユーザー応答時間への寄与を照合する。UAT側の遅延とは分け、Prod p95増加<=300msを暫定判定値とする。各run 1,000未満は評価不能 判定値は同じCommon VPCのk6 clientで単調時計によりHTTP呼出し開始から応答本文読取完了まで計測した成功応答のp95。各runのp95からdirect baseline p95を引き、300ms以下か判定する。失敗/timeoutは別に計数し、成功サンプルが1,000未満なら評価不能。内部区間のpercentileは足さず、Correlation IDで個別requestを突合する。 |
| TC-005 | UAT遅延p95<=5秒 | PF-002 | 未実施 | Lambda①受信からUAT API受信までを同一Correlation IDで記録。正常負荷の5分窓でsample 100件以上、各窓p95<=5秒。100件未満は評価不能、retry/障害窓と分離 |
| TC-006 | Correlation IDで原因特定 | AV-002/FR-011 | 未実施 | relay internal、mask、SQS enqueue、SQS receive、Lambda② handler、UAT network、UAT app/DB、intentional stop、failover directを個別誘発し、errorType/CloudTrail/queue/DB/ingressPathの証跡で原因を1つに分類 |
| TC-007 | 同一resource順序と処理期限 | FR-006/PF-003/QA-001 | 未実施 | Lambda① timeout 7秒/lease 15秒、Lambda② timeout 30秒/lease 35秒、Main visibility 180秒を照合。完了順逆転、SendMessage結果不明、sequence gap、DLQ guardを試し順序維持またはfail-closedを確認 |
| TC-008 | 重複冪等性 | AV-004/QA-001 | 未実施 | DB transaction内の同一Idempotency-Key retry、処理後response loss、5分超再送、60日保持を確認。業務効果1回、in-place HMAC key rotationなし |
| TC-009 | transient retry | FR-007/AV-005 | 未実施 | HTTP試行総数は永続sequence counterで論理リクエスト全体4回まで。Lambda② timeout 30秒、execution開始後27秒deadline、Main visibility 180秒、redrive `maxReceiveCount=5`（初回込み）を照合。408/425/429/500/502/503/504/送信前timeout/処理後response lossを分け、SQS再配信をまたぐ累積上限、同じkey/body、HTTP予約後crash時に枠を返さないことを確認。remaining time 8秒未満でHTTP試行0回、failure save/ACK未完了時は非ACKとしHTTP枠を追加消費しない。枯渇後unknownはfailure queueへ隔離。501/505等は再試行せず、SQS受信回数とHTTP試行を別計数 |
| TC-010 | permanent隔離 | FR-007/AV-005 | 未実施 | 3xxは`redirect`として追随・再試行せず隔離し、501/505は`unsupportedHttp`、400/401/403/404等は`permanentHttp`、409 hash不一致は`idempotencyConflict`に分類する。failure record保存・queue send・結果不明時の非ACKを検証。4 HTTP試行後にfailure record保存を継続失敗させてSQS再配信を起こし、追加UAT HTTPが0回のまま隔離保存だけを再試行することを確認。source ACKはsourceAckReady後のみ |
| TC-011 | DLQアラート | FR-011/OP-001 | 未実施 | DLQ 1件でWarningとRunbook遷移。guard失敗・本番API停止は別のCritical routeへ、Info事象へ誤分類されないことを確認 |
| TC-012 | UAT負荷制御 | FR-006/FR-007/PF-004 | 未実施 | batch size 1、MaximumConcurrency=2、同一Group直列・異なるGroup並列、滞留/age監視、非破棄を確認 |
| TC-013 | PII masking | SE-001 | 未実施 | Authorizationと非秘密の合成credential markerがSQS本文/属性、DLQ、failure envelope、ログにないことを確認。phoneは`m_[a-z2-7]{26}`（prefix込み28文字）、決定的で128 HMAC bitを保持。値や実Secretを証跡へ保存しない |
| TC-014 | masking/AppConfig failure分離 | FR-005/AV-003/SE-001/OP-003 | 未実施 | warm cacheへ有効設定を読ませた後、取得/schema/version/expiryの各refresh失敗でLKGを使わず、Prod応答継続・SQS 0件を確認。独自署名要件なし |
| TC-015 | auth credential分離 | SE-002 | 未実施 | ECS execution/task role分離、Lambda①〜⑥各Role（Lambda⑥はlogging-only、API invoke resource policy限定、isolated subnet、CloudWatch Logs VPCE egressだけ、steady-state EC2 permissionsなし）、Prod/UAT Secret分離、Lambda① finite route LeadingKeysとdynamic Group table action境界、Lambda④ AppConfig/ROUTE53/GLOBAL replay gate権限、Prod Bearer rotationを確認 |
| TC-016 | 機密ログ防止 | SE-003 | 未実施 | Service A Next.js、API Gateway、Lambda、Service B、ALB各sinkでPII path/query、Authorization、body/response、URL、例外文を除外 |
| TC-017 | 重要度別アラート | FR-011/OP-001 | 未実施 | p95は5分period、sample>=10、>5秒、3 period中2 datapointでWarning。0/1 breachは非通知、2/3または3/3 breachで通知。sample<10はNoDataとして判定対象外 |
| TC-018 | deploy rollback | OP-002 | 未実施 | ECS Circuit Breakerと旧task definition、Lambda Aliasを旧Version 100%へ復旧。Actions途中停止後の同一workflow再実行とIaC drift確認 |
| TC-019 | mirroring停止 | FR-005/OP-003 | 未実施 | UAT maintenanceはESM停止後にin-flightを完了し、enqueue継続。緊急PII疑いはenqueue/forward双方を遮断 |
| TC-020 | mirroring再開 | FR-005/OP-003 | 未実施 | gate/latch、queue/DLQ/sequence状態と設定伝播を確認し、ESMを最後に段階再開。未転送gap中は再開しない |
| TC-021 | 移行/切戻し | MG-001 | 未実施 | freeze済みService A artifactの既存UI/API呼出しをPlaywrightから1秒間隔で繰り返し、通常のkeep-alive再利用を含めDNSをrelayへ切替/切戻しする。DNS切替時刻、最初の認証付き成功時刻/結果、失敗数、最大連続gap、mirror停止/再開時刻と停止継続時間を記録し、0失敗を目標とする。テスト専用retryは追加せず、測定分解能1秒・Route 53/DNS/client cacheのため保証値とは扱わない 各切替方向のDNS変更申請時刻とINSYNC、最後の切替前成功、最初の切替先での認証付き成功、ミラー停止/再開の実効UTC時刻をRFC 3339で記録する。最大連続gapは最大連続失敗probe数と前後の成功間隔を併記し、片側成功なしは未確定とする。 |
| TC-022 | cost/delete | CO-001 | 未実施 | 月1回8hと毎日8hを分離。RDS snapshot+delete/restore案と7日後の自動再起動を含め、PrivateLink・execute-api VPCE・DNS Firewall・残存課金を照合 |
| TC-023 | UAT CRUD業務結果 | QA-001 | 未実施 | CRUD登録/更新/削除、PostgreSQL transaction rollback、外部副作用なしを業務データで確認 |
| TC-024 | Service A不変 | CT-001 | 未実施 | freeze manifestのsource treeとMarkdown/OpenAPI両契約digestをCIで照合。許可済み接続先設定以外のsource差分を検知 |
| TC-025 | API互換性 | FR-003/QA-001 | 未実施 | Prod公開schemaはUUIDv4限定。UAT opaque ID/phoneは内部schemaと有効lease時だけ受理。required-header/invalid IDの400、403/default、body/path不一致422を検証。一覧limit 1〜100、after/nextCursorの走査、重複/不正queryの拒否、Unicode文字数境界、直接/Relay応答互換を確認 |
| TC-026 | 未変更failoverと復旧安定化 | FR-010/AV-001/AV-002/CT-001 | 未実施 | RTOは最初の認証付きHTTP 200。state write失敗時のGlobal pause/ESM代替、全制御失敗の不確実性通知、Prod mutation突合、gate close禁止条件を検証 |
| TC-027 | failover auth互換性 | SE-002 | 未実施 | TLS/Bearerを保護された非破壊APIで確認。valid token成功、synthetic invalid tokenはRelay/direct双方で401/403。公開/healthは認証確認に使わない |
| TC-028 | Fault Injectionの本番隔離 | FR-012 | 未実施 | 専用検証アカウント、allowlist/SCP/IAM Deny/CloudTrail。未認証、期限切れ、対象外ARNの各起動要求が拒否され、event/変更が発生しないことを確認 |
| TC-029 | failure queue手動再送 | FR-008/PF-003 | 未実施 | operator preflightはmain ESM Disabled、Lambda② executions=0、in-flight=0、対象sequenceとUAT version一致を必須とし、ESM enabled/in-flight中やversion不一致はHTTP呼出し0回で拒否する。Lambda④の処理lease activeも拒否。別attemptIdを使ってもfailure recordは永続`manualReplayAttemptsConsumed`で3回目まで許可、4回目を拒否し、予約後crashでも枠を戻さない。同一Group内の異なるfailure recordをまたぐGroup roundはrelease前にactor/changeId付きで永続`manualReplayRoundsConsumed`を原子的予約し、3 roundまで許可、4回目を拒否する。予約後crashでも枠を戻さない。各gate失敗時はUAT呼出しなし。COMPLETEは業務結果照合後`RESOLVED_NO_REPLAY`とし再送しない。後続の状態不明は拒否し、既知の後続は保持。Lambda④にSQS/ESM権限なし 両分岐でGroup roundをInvoke/解決前に予約する。上限到達後のCOMPLETE/未完了はInvoke・Group解除・failure source削除・main ESM再開がすべて0回。同じrecoveryIdの処理再開と異なる所有者の競合、予約/解除/削除後のcrashを試す。承認付き所有者交代ではcounterを維持して続行でき、未承認交代・旧所有者の操作は拒否する。同じrecoveryIdの続行では再加算しない。別recoveryIdの上書きと完了済み副作用の再実行を拒否する。正規workflowだけがRoleを引き受け、同じEnvironmentの別workflowは引受を拒否される。Main queue in-flightの非ゼロ・取得不能時は停止する。 |
| TC-030 | SQS payload上限 | FR-006/FR-013 | 未実施 | normal masked envelope body+属性332 KiB/332 KiB+1、failure metadata 8 KiB/8 KiB+1、failure queue合算340 KiB/340 KiB+1、attribute-only超過、MirrorFailureRecords全item 350 KiB/350 KiB+1を個別確認。metadata最大8 KiBを含むfailure queue上限を超えた場合はfailure queue SendMessage 0回・source非ACK・DLQ保全。算出不能/上限超過時はPIIを含まないsize error、Prod応答維持。DynamoDB 400 KB item制限に50 KiB以上余裕 |
| TC-031 | 本番/UAT同一イメージ昇格 | FR-002/OP-002 | 未実施 | ECR image digestと両ECS task definitionのdigest一致、環境設定・Secret分離を確認し、digest・実行時刻・証跡を記録 |
| TC-032 | PII pre-send leak detectorと緊急遮断 | FR-005/SE-001/OP-001/OP-003 | 未実施 | synthetic sentinelをmasked envelopeに残す故障を注入し、SendMessageなし、値を含まない`PiiLeakDetected`、Global latch open、以後のLambda① enqueue拒否、queue policy/UAT ingressの二次遮断を確認 |
| TC-033 | 緊急latch read障害のfail-closed | AV-003/SE-001 | 未実施 | DynamoDB Global latch readをtimeout/denyし、Prod応答は継続、SQS登録/UAT転送は0件、原因metric/logにSecret/PIIがないことを確認 |
| TC-034 | Failover health-checker自身の障害 | FR-009/FR-011/AV-001/OP-001 | 未実施 | Relay-only/Prod-only/両方の障害を分離し、route-state更新失敗時のGlobal pause/ESM、全停止失敗時のCritical不確実性、metric/Alarm/DNS動作を検証 |
| TC-035 | health-checker障害時の承認DNS fallback | FR-010/AV-001/SE-002/OP-002 | 未実施 | CDK outputに固定されたProd ALB DNSName/HostedZoneIdだけを使う。改ざんtargetはRoute 53呼出し前に拒否し、Alias pairをatomic変更/復元、INSYNC、認証付きAPI、approval/CloudTrailを確認 |
| TC-036 | DNS Firewall allowlistと監視 | SE-004/SE-003/CO-001 | 未実施 | exact FQDN/CNAME allowlist、5分1-block Warning、10-block 3/5-period Critical、missing log heartbeat別監視、費用前提を検証 |
| TC-037 | API/Lambda payload境界 | FR-013/AV-003 | 未実施 | 最大文字数とJSON escapeを使う合成一覧100件の各ページが2 MiB以下であることを確認。JSON request body 2 MiB/2 MiB+1、path+query 7000/7001 characters、combined header values 7500/7501 UTF-8 bytes、absolute URL 8192/8193 charactersを境界試験する。AWS hard quotaのcombined header values 8000/8001 bytesもGateway前段で試し、上限+1でLambda① invoke/Prod HTTPが0回であることを確認する。body-bearing POST/PUTのContent-Length欠落・不正・重複・chunkedはProd送信前413、bodyless GET/DELETEのheader欠落/0は許可し、non-zero/Transfer-Encodingは拒否する。HTTP clientのnormal/keep-alive/chunked挙動、request-target長、multi-value header表現、413応答をPhase 3 PoCで確認し、結果不明ならDNS切替を禁止する。Prod response body 2 MiB/2 MiB+1とresponse envelope 5 MiB/5 MiB+1は超過時bodyなしsanitized 502。本文をlogせずbinary/multipart非対応を確認 AWS実経路では境界ごとに他のprobe上限を固定し、AWS hard quotaはラボの隔離fixtureで確認する。API Gatewayはmethod ARN 1600/1601 bytesを試し、超過時414、Lambda①/Prod 0回。Lambda⑥のapp上限超過は413、Lambda①/Prod 0回。serialized Lambda request/response envelope 5 MiB/5 MiB+1は合成event/response fixtureで個別測定。request event超過はLambda①に到達した場合にProd前413、Prod 0回。実経路では許可入力のescapingと最大metadataの組合せを測り、5 MiB以下をPoCで確認する。 |

## 記録フォーマット

各テスト実施時は、前提条件、実行コマンド、時刻、期待結果、実結果、Pass/Fail/未実施、証跡、発見課題、改善案、対応要件IDを追記する。個人情報・Secret・生bodyは証跡へ保存しない。
