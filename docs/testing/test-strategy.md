# TDD・テスト戦略

## 1. ループ

各機能で次の記録を残す。

1. Red: 実装前に期待動作テストを追加し、意図した失敗を確認。
2. Green: 最小実装、対象テストと関連回帰テストを実行。
3. Refactor: 責務・命名・重複を整理し、同じテストを再実行。
4. Review: Code/Security/SRE/QA/Costの必要な役割が独立確認。

## 2. 層別

| 層 | 対象 | ツール/証跡 |
|---|---|---|
| Unit | HMAC、mask、route、header、error/retry、IDs、config、log sanitize | Vitest、coverage |
| Integration | Service B + PostgreSQL、transaction、idempotency、migration | Testcontainers PostgreSQL |
| Relay integration | Lambda①のprod response優先、SQS message、timeout/failure | in-memory fake + LocalStackは補助 |
| Forwarder integration | SQS event、partial failure、retry、DLQ、UAT HTTP | fake server + SQS contract |
| Contract | Prod/UATの同一API schema/status/auth | OpenAPI/TypeScript contract test |
| Infrastructure | VPC/route/SG/RDS private/SQS FIFO/IAM/alarms/DNS Firewall allowlist・association・log・metric filter | CDK Assertions、cdk synth |
| E2E | Service A → Prod response → UAT DB | Playwright + API test |
| Performance | direct/relay/mirror/UAT delay/queue backlog | k6、p50/p95/p99/error/throughput |
| Resilience | Lambda faults, UAT stop, RDS fail, failover/failback | fault injection script、承認済AWSのみ |

## 3. 重要なRedケース

- 未認証は本番/UAT/SQSへ到達しない。
- AppConfig取得失敗は本番継続・UAT停止。
- mask失敗/SQS timeoutは本番レスポンスを保持し、fire-and-forgetしない。
- 408/425/429/500/502/503/504/timeoutはsequence台帳の永続`httpAttemptSlotsConsumed`で論理リクエスト全体4 HTTP試行まで。各送信前に条件付きslot予約し、SQS再配信/record保存失敗後も超過しないことを統合テストと合成fault serverで確認する。枠消費後は隔離record保存だけを再試行する。501/505を含むその他の4xx/5xxと400/401/403/404/412/415/422は再試行しない。409はIdempotency-Key再利用時の異なるhashとして隔離し、同一hashは元の2xx/204と`Idempotency-Replayed: true`で返す。
- Performance suiteはProd p95をdirect baseline / relay mirror off / mirror normal / UAT delay / queue backlog / UAT stoppedの各条件で独立計測し、UAT遅延や滞留の障害分離中もProd p95/error rateを比較する。判定値は同じCommon VPCのk6 clientで単調時計によりHTTP呼出し開始から応答本文読取完了まで計測した成功応答のp95。各runのp95からdirect baseline p95を引き、300ms以下か判定する。失敗/timeoutは別に計数し、成功サンプルが1,000未満なら評価不能。内部区間のpercentileは足さず、Correlation IDで個別requestを突合する。 各runは`runId`とUTC開始/終了をk6証跡へ記録する。Lambda①は単調時計でProd HTTP呼出し開始〜bounded response読取完了を`prodHttpDurationMs`、SQS SendMessage開始〜応答完了を`sqsEnqueueDurationMs`としてrequest logへ別記録する。Logs Insightsでrun時間窓の各p50/p95/p99を集計し、Correlation IDでk6 sampleとrequest logを照合する。Correlation IDをmetric dimensionにしない。
- 同じIdempotency-Keyの再送でDB効果が1回。HMAC keyはproject epoch中固定し、in-place rotationは行わない。UAT idempotency rowは60日以上保持し、保証期間経過後の再利用は契約対象外とする。
- 同一MessageGroupの順序、異なるGroupの並列。
- `MirrorGroupBlocks`の条件付きblock、blocked後続の保全、先行再送成功後の監査付き解除、manual replay最大回数。Replay Redではfailure recordの`manualReplayAttemptsConsumed`とGroupの`manualReplayRoundsConsumed`の永続counter、異なるfailure recordを跨ぐ3 round上限、Group release前のactor付きatomic reservation、予約後crashでも枠を戻さない条件を確認する。ESM Disabled・Lambda② executions=0・in-flight=0・UAT version一致を確かめ、gate不一致時はUAT HTTP 0回であることを確認する。両分岐でGroup roundをInvoke/解決前に予約する。上限到達後のCOMPLETE/未完了はInvoke・Group解除・failure source削除・main ESM再開がすべて0回。同じrecoveryIdの処理再開と異なる所有者の競合、予約/解除/削除後のcrashを試す。承認付き所有者交代ではcounterを維持して続行でき、未承認交代・旧所有者の操作は拒否する。同じrecoveryIdの続行では再加算しない。別recoveryIdの上書きと完了済み副作用の再実行を拒否する。
- TC-015/029ではoperatorが直接DynamoDB更新・replay alias Invoke・ESM更新できないことを確認する。保護された再送workflowだけが承認後に操作でき、未承認・main以外・任意条件式は拒否する。同じEnvironmentの別workflowは `job_workflow_ref` が違うためRoleを引き受けられない。Main queue in-flightの非ゼロ・取得不能時は停止する。
- 生PII/token/bodyがログ/SQS/DLQにない。
- Retry Redは各Lambda invokeの27秒deadline、remaining timeが8秒ちょうどなら許可・8秒未満ならHTTPを開始しない境界を確認する。SQS再配信後も論理HTTP枠が保持される。
- Lambda⑥ REQUEST authorizerはbodyを受け取らず、Content-Lengthと全header valueのUTF-8 byte長だけを検査し、event/header値をserialize/logしない。Lambda⑥をisolated subnetへ配置し、CloudWatch Logs VPCE SGのTCP 443だけへのegress、NAT/public routeなし、steady-state EC2 ENI permissionなしをCDK Assertionsで確認する。API resource policyは対象REST APIに限定し、Lambda①/Prodへ到達させない。Content-Length/chunked/header/path/URLのPoCが不成立なら接続先を切り替えない。
- TC-037の実経路PoCは独立したfixtureで各境界を試す。body 2 MiB/2 MiB+1、path+query 7000/7001 characters、combined header values 7500/7501 UTF-8 bytesのapp上限超過はLambda⑥で413、Lambda①/Prod 0回。隔離fixtureでAWS hard quotaのabsolute URL 8192/8193 characters、combined header values 8000/8001 bytes、method ARN 1600/1601 bytesを分離し、超過はGatewayで拒否しLambda①/Prod 0回、method ARN超過時414を確認する。
- TC-037の合成fixtureはserialized Lambda request/response envelope 5 MiB/5 MiB+1を検証する。request event超過は起動済みLambda①で413、Prod 0回。Prod response body 2 MiB/2 MiB+1とresponse envelope 5 MiB/5 MiB+1は独立に測り、超過時bodyなしsanitized 502とする。実経路で許容される最大metadataとescapingの組合せがrequest/response envelope上限以内か確認し、不明時もDNSを切り替えない。
- TC-021 migration continuityはService A freeze artifact digestを確認し、既存UI/API呼出しをPlaywrightで1秒間隔に継続する。既存keep-alive接続の再利用、認証結果、失敗数、最大連続gap、mirror停止/再開時刻・停止継続時間を同じUTC時系列の証跡へ記録する。テスト専用retryを追加しない。各切替方向のDNS変更申請時刻とINSYNC、最後の切替前成功、最初の切替先での認証付き成功、ミラー停止/再開の実効UTC時刻をRFC 3339で記録する。最大連続gapは最大連続失敗probe数と前後の成功間隔を併記し、片側成功なしは未確定とする。
- `Host`/absolute URLでSSRFできない。
- Route 53のPrimary/Secondaryの証明書、auth、contractが一致する。
- DNS Firewallで各VPCの必要FQDN/CNAME chainだけが許可され、未許可名がblockされてもQNAMEが通常ログ・Alarmへ漏れない。Firewallのfail-closed挙動がProd依存DNSへ与える影響を分離検証する。
- Primary route-control heartbeatが150秒より古い、欠落、不正、read失敗の場合はLambda①のenqueueとLambda②のUAT I/Oをfail-closedにし、Lambda② ESMを停止する。health-checker障害とDNS fallbackが同時に起きても順序を飛ばさない。
- SQS本文+MessageAttributesは340 KiB、failure metadataは8 KiB、MirrorFailureRecords全itemは350 KiB以下であることを別々に境界試験する。上限超過/算出不能ではSQS送信やDDB保存をしない。

Red/Greenの証跡には、テストファイル、実行コマンド、意図した失敗の出力、実装後の成功出力、commit SHA、coverageを記録する。失敗テストを削除・skipしてGreenにしてはならない。

DNS Firewall・VPC・Route 53の実動作、障害注入、AWS上の性能測定はPhase 0では実行しない。設計とCDK AssertionsをPhase 2以降に追加し、実AWS試験は対象アカウント、対象リソース、費用上限、承認記録を確認してから行う。

## 4. CI Gate案

TC-024は、候補がmanifestの許可先と候補設定を同時に変更しても、保護baseのmanifestとvalidatorで未承認originを拒否することを確認する。承認済みbase manifestが取得できない場合も失敗させる。

PR必須チェックは、`npm ci` → ESLint → Prettier check → TypeScript strict typecheck → unit/coverage → Testcontainers integration → contract → CDK Assertions → cdk synth → Docker build → dependency audit → Service A freeze checkとする。要件ID・TC IDのトレーサビリティlintも実行し、受入テストに記載されたすべての要件IDが対応表にあり、存在しないTC/要件IDや未リンクの組合せがないことを検証する。各stepが非0終了、coverage閾値未達、CDK diff未承認、freeze差分、dependency audit high/critical、traceability不整合でPRを失敗扱いにする。AWS deployは別workflowで、`id-token: write`とEnvironment approval後だけ実行する。デプロイ後はhealth/contract/E2E smokeを必須とする。

カバレッジ目標は全体80%以上、mask/idempotency/error分類/route/authなど重要処理90%以上。ただし数値達成だけのテストは追加しない。
