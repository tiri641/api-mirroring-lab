# PR #1 レビュー記録

> この文書の「初回」「二次」所見とその対応は各レビュー対象SHA時点の履歴である。現在の設計と異なる記述（Private Endpoint Health Check方式、`maxReceiveCount=2`、旧費用placeholder/換算値等）は当時の記録であり、現行仕様の根拠にはしない。最終同一差分レビューを文書末尾に追加し、現行diffと分けて扱う。

## 対象

- PR: [Phase 0：非同期APIミラーリング基盤の設計・実現可能性調査](https://github.com/tiri641/api-mirroring-lab/pull/1)
- 初回レビュー対象SHA: `150b2fe`
- レビュー役割: Architect、Code Review、Security Review、SRE Review、Cost Review
- 方針: レビューエージェントは読み取り専用。Critical/Highを残したままmergeしない。

## 初回レビュー結果

初回レビューは全役割で「条件付き未承認」または「Request changes」だった。Critical/Highの主な論点は以下のとおり。

| 分類 | 主な論点 | 対応方針 |
|---|---|---|
| Security | 認証結果確定前のSQS登録、ALBログへのPII、AppConfig/OIDC/Fault Injectionの境界、IDのPII混入 | 順序、opaque ID、設定writer分離、OIDC条件、検証アカウント/allowlistを設計へ追加 |
| SRE | RTO方式、ミラー欠損RPO、retry/visibility timeout、順序保証、failover/failback | HA検証プロファイルとラボプロファイルを分離し、数値・証跡・ベストエフォート境界を明記 |
| Architect | Lambda timeout、ALB→ECS SG、VPC DNS、API mapping、TLS SAN、図の経路 | 設計本文・図・検証条件を具体化 |
| Cost | Private CA除外、NATのVPC単位、削除残存課金、短時間稼働上限、HA費用 | ラボ/HAの費用を分離し、月8時間上限・削除台帳・別予算を追加 |
| Code | 受入テストと要件ID、停止flag、failure queue、削除Runbook、Service A server-only | トレーサビリティ、キュー表、状態遷移、削除確認、Secret境界を追加 |

## 修正内容

- 本番401/403を受けた場合はSQS登録しない順序へシーケンス図と本文を変更。
- API Gateway 8秒、Lambda① 7秒、Prod 3秒、AppConfig 200ms、mask 300ms、SQS 1秒のtimeout budgetを追加。
- Lambda②のHTTP timeout、overall deadline、Visibility timeout 180秒、DLQ `maxReceiveCount=2`を追加（HTTP retryではなく、stale lease guardがESMを止めるまでの保護再受信）。
- `api.example.internal`のFailover時もService B側でBearer認証を必須化。
- Private Endpoint Health CheckをHAプロファイルの自動切替候補として固定し、低コストラボではRTO合否を判定しないと明記。
- `prodAccepted - sqsSent`、Failover欠損期間、Outbox対象外のベストエフォートRPOを明記。
- AppConfig writer Role、JSON Schema、version、fail-closed policy、有限policy ID、CloudTrailを追加。
- OIDCの`aud`/`sub`、protected Environment、Role分離、Fault Injectionの専用境界を追加。
- ALBアクセスログのraw URL前提を修正し、path/queryの非PII契約とHMAC opaque IDを追加。
- VPC DNS、Peering DNS resolution、ALB→ECS SG、API mapping、ALB subnet条件、TLS SANを追加。
- failure queue/DLQ/manual replayのキュー構成、ACK条件、保持期間を固定。
- 要件ID `MG-001`、`CT-001`、`QA-001`、`FR-012`のトレーサビリティとTC-028を追加。
- 削除Runbookにタグ棚卸し、依存順、残存課金、翌日確認を追加。

## 二次レビュー結果（2370f33対象）

Architect、Security、SRE、Cost、Code/QAを独立コンテキストで再起動した。二次レビューではCritical/Highが残ったため、次の修正を行った。

- AppConfigの取得・署名・schema・version・期限検証失敗時は常にfail-closedとし、last-known-goodを実行に使わない。
- Service BのProd/UAT task自身がvalidator Secretを参照し、直接FailoverでもBearer認証を迂回できない設計へ変更した。
- 変更系routeのIdempotency-Key、client-generated UUID、非PII path IDを必須化し、SQS用resource keyを32文字HMACへ固定した。
- Lambda②はHTTP最大4試行・overall 27秒・Lambda 30秒・failure queue 1秒とし、SQSのredriveは`maxReceiveCount=2`のhandler保護だけに限定してHTTP retryの乗算を防止した。
- SQSの保持期限80%/90%、drain ETA、`prodAccepted-sqsSent`閾値、Runbook actionを追加した。
- Private Endpoint Health Checkの3 AZ source、VPCE/ALBへのSG許可、relay/directのprobe経路を明記した。
- Lambda①のSQS送信hard deadlineを250msへ変更し、p95 300ms目標との境界を明記した。
- UAT buffer-onlyと完全停止をflag/ESMの状態として分離し、手動再送のdeduplication IDとGroup保留を固定した。
- OIDCのUAT/Production `sub`、Action SHA固定、`iam:PassRole`/`PassedToService`/digest制約を追加した。
- Fault Injectionを専用検証アカウントへ限定し、同一アカウントlab Role方式を除外した。
- 二次レビュー時点で受入テストTC-029/030、TC-028のPhase 9ゲート、トレーサビリティ、当時のコスト試算を更新した。その時点の暫定試算は後続のPrivateLink処理費・LCU整理で置き換わっている。現在の費用前提と未解消差分は[コスト見積](../cost/estimate.md)を参照する。

二次レビュー時点の指摘は、設計修正後に同じ5役で再確認する。AWS実環境、CDK、テスト、RTO、最新価格はPhase 1以降の実測対象であり、未実施を成功扱いにしない。

## 最終修正内容

- `MirrorGroupBlocks`を追加し、順序保証routeで先行failure後のGroupを永続的にblockする。block状態保存とfailure queue送信の両方が確認できるまで元メッセージをACKしない。
- blocked後続の保全、manual replay 1メッセージ最大3回・Group再開ラウンド最大3回、条件付き解除と監査IDを明記した。
- AppConfig Data PlaneのIAM actionを`appconfig:`へ統一し、`StartConfigurationSession`のResource制約、CloudFormation service roleのPassRole経路を明記した。
- Private Endpointの`privateDnsEnabled=true`、Health CheckのFQDN/SNI/HTTPS string match、Relay healthとProd downstream healthの判定範囲を固定した。
- マスキング後UTF-8 JSON本文とMessageAttributesの合計512KiB境界、FR-013、TC-030を追加した。
- DynamoDB Gateway Endpoint、CloudWatch Metricsの削除不可、HMAC rotation時のresource/group安定性、ALB raw URL loggingのラボ無効化を追記した。
- `.gitignore`で`.env`、秘密鍵、credential系ファイルを追跡対象から除外した。

## 追加機密情報レビュー

独立Security Review Agentが読み取り専用で、作業ツリー、追跡ファイル、全ブランチ/コミット履歴、Gitオブジェクト、コミットメッセージ、機密ファイル名を確認した。AWS access key、GitHub/OIDC token、JWT/Bearer実値、秘密鍵、DB接続文字列、実在PII、本番データは検出されなかった。

専用scanner（gitleaks/trufflehog）は実行環境に存在しなかったため、値を出力しない`rg`、`git grep`、Gitオブジェクト走査を実施した。PR/push向けのGitleaks workflowは候補差分に存在するが、このレビュー時点でAction実行結果は未確認である。GitHub側Secret Scanningと外部AWS Secrets Managerの内容も未検証であり、この静的レビューをsecret scanner成功の証跡とは扱わない。

## 2026-11-29 同一candidateの横断レビュー

対象はbase `557fd0d6ea295ae2c1826c0ef7887feb59643499`からcandidate `8d1ec26a471c23de848d4d211ad7f5d527068d15`までの完全差分。Architect、Security/機密情報、SRE、Cost、Code、QAの6役を独立コンテキストで同一SHAに対して実施し、レビュー中は差分を固定した。個人情報・credentialの実値を出力せず確認した。

| 役割 | Critical | High | Medium | Low | 主な検出事項 |
|---|---:|---:|---:|---:|---|
| Architect | 0 | 2 | 1 | 0 | SQS 512 KiBとDynamoDB 400 KBの不整合、Lambda④ replay gateとIAM/runbookの不足、Service A clientでのRTO測定不足 |
| Security/機密情報 | 0 | 0 | 2 | 0 | Lambda① route/dynamic Group key permission境界、Service A freeze例外の認証Secret ARN許容。実値漏えいは検出なし |
| SRE | 0 | 1 | 2 | 0 | HTTP試行上限がhandler内だけで、failure record保存失敗後のSQS再配信で累積上限を超過 |
| Cost | 0 | 0 | 0 | 1 | CMK利用を示唆する暗号化記述と見積前提の不一致 |
| Code | 0 | 2 | 2 | 3 | ALB SG egress不足、SQS/DDB item上限不一致、JSON escape後のLambda event境界、checkerの未対応検出等 |
| QA | 0 | 0 | 3 | 0 | TC-017 alarm期待値、TC-021 downtime測定、TC-004 UAT遅延/滞留時のProd性能計測不足 |
| **重複統合後** | **0** | **4** | **9** | **3** | 全指摘の処置はこの記録の次回SHAレビューで確認する |

修正方針: 指摘単位で周辺1文書だけ直すのをやめ、正本→派生設計→IAM/SG→Runbook→受入台帳/個別記録→静的checkerの関連範囲を一組で変更する。とくに再試行は`httpAttemptSlotsConsumed`をsequence台帳へ永続保持し、各HTTP送信前に条件付きで予約する。4枠消費後はSQS再配信をまたいでもUAT HTTPを追加せず、隔離保存だけを再試行する。

## 2026-11-29 同一candidateレビュー（c8ea527）

対象はbase `557fd0d6ea295ae2c1826c0ef7887feb59643499`からcandidate `c8ea527931e8b729401df2854cce362d5a939722`までの全差分。Architect、Security/機密情報、SRE、Cost、Code、QAの6役が独立して同一candidateを確認した。Critical 0、High 0、Medium 10、Low 6（root cause統合後）。Cost指摘なし。過去のbatch開始/終了時刻は記録されていないため所要時間は未記録とする。

| ID | 重要度 | 不変条件 | 指摘と修正 | 回帰確認 |
|---|---|---|---|---|
| M-01 | Medium | API payload / authorizer security | Lambda⑥がVPC外でAuthorization headerを受け、public egressが残る。isolated subnet、Logs VPCE TCP 443限定egress、steady-state ENI権限なしへ変更しIAM/Network/Cost/TC-015を同期 | `test_payload_guard_has_logs_only_egress`、`test_payload_guard_steady_state_iam_has_no_eni_permissions`、checker |
| M-02 | Medium | manual replay | Runbook/operator IAMでGroup round counterを解除前に予約する契約が不足。persistent `manualReplayRoundsConsumed < 3`を原子的に予約し、別failure record横断・actor・crash後も枠を戻さないよう統一 | Runbook/IAM/TC-029 mutation tests、checker |
| M-03 | Medium | API payload limits | Private API combined header quota 8,000 bytes、URL 8,192 charactersを明記し、request budgetを7,500 bytes/7,000 charactersへ制限。header byteとURL characterの単位を分離 | quota数値mutation、TC-037、checker |
| M-04 | Medium | migration gate | DNS切替前にContent-Length/chunked/header/full URLを含むTC-037 PoC合格を必須化。不合格・未実施・不明なら切替禁止 | `test_migration_cutover_requires_recorded_payload_poc_pass`、checker |
| M-05 | Medium | payload invariant guard | authorizer Content-Length数値がbody capから独立して変わる余地を修正し、本文/authorizer/response数値を機械比較 | `test_authorizer_content_length_cap_matches_raw_body_contract`、`test_authorizer_does_not_exceed_body_limit_when_other_copy_remains` |
| M-06 | Medium | traceability | ID reference suffixと要件ID重複を見逃す可能性を修正。case-insensitive token境界、各台帳の重複ID検査を追加 | malformed suffix、duplicate ID mutation tests、checker |
| M-07 | Medium | review snapshot | reviewer間で異なるSHAを読むリスクを修正し、同一candidate SHA・同一batch・clean worktreeをREADME/checker/testで強制 | same-SHA mutation test、checker |
| M-08 | Medium | performance attribution | Prod HTTP時間とSQS enqueue待ちを別フィールドで測定し、UTC run window、runId/Correlation ID突合、Logs Insights集計を記録 | `test_performance_strategy_names_timing_fields_and_aggregation`、TC-004、checker |
| M-09 | Medium | test evidence | acceptance/individual record/test strategyの独立条件がcheckerで落ちていた。各文書別のboundary、deadline、manual replay gate、migration continuity guardを追加 | mutation suite、checker |
| M-10 | Medium | requirement uniqueness | 受入欄の同じ要件IDが重複してもset化で隠れる点を修正し、requirements/traceability/acceptance/recordsで一意性を検査 | `test_duplicate_requirement_id_is_rejected`、checker |
| L-01 | Low | Service A freeze | URL validatorが空の`?`/`#` delimiterを受け入れる境界を拒否 | `test_empty_query_delimiter_is_rejected`、`test_empty_fragment_delimiter_is_rejected` |
| L-02 | Low | Markdown validation | reference-style local linksも壊れた参照先検査へ追加 | `test_reference_style_markdown_links_are_checked` |
| L-03 | Low | TC-037 response boundary | response body/envelope上限+1時に本文なしsanitized 502となる期待値をacceptance/individual record双方へ追加 | TC-037 mutation tests、checker |
| L-04 | Low | retry test evidence | retry strategyに27秒deadlineおよび残り8秒境界の試験条件を追加 | retry strategy mutation、checker |
| L-05 | Low | manual replay test evidence | persistent counter、release前予約、quiescence/version gate、予約後crash、UAT HTTP 0回をstrategyへ追加 | manual replay strategy mutation、checker |
| L-06 | Low | migration test evidence | freeze artifact digest、1秒probe、keep-alive、auth結果、mirror停止/再開時刻をstrategyへ追加 | migration strategy mutation、checker |

この修正候補を固定した後、変更Invariantのownerと隣接cross-cut reviewerを同一SHAで再確認する。今回の再確認batchでは開始/完了UTC時刻と役割別所要時間を記録する。修正前candidateの承認は流用しない。

## 2026-11-29 同一候補 e2839f1 のレビューと対応

Architect、Security/機密情報、SRE、Cost、Code、QAの6役が候補 `e2839f15cb47a36e3ec3473ff4547d84193f59e5` をレビューした。原票はCritical 0、High 1、Medium 14、Low 6（重複集約前）。開始/完了時刻の証跡は未取得。

| 区分 | 問題と影響 | 対応と再確認箇所 |
|---|---|---|
| High / SRE | Runbook手順4のCOMPLETE分岐が、手順6にしかないround上限を通らず解除・削除・ESM再開に進める | [共通予約・完了手順](../operations/runbooks.md)を先に通す。永続counter、recoveryId、operatorの予約権限、Lambda④の検証責務をそろえ、TC-029に両分岐と中断を追加した。 |
| Medium / Security | 候補PRがmanifestも変更すると、許可先を書き換えられる | [移行設計](../operations/migration.md)で保護baseからmanifestとvalidatorを読み、候補は比較対象として扱う。実際のrequired checkはPhase 1の作業。 |
| Medium / Architect・QA | 5 MiB event上限、method ARN quota、HTTP拒否層が区別されていない | [API設計](../design/api-proxy.md)とTC-037をそろえ、AWS実経路と合成fixtureを分けた。 |
| Medium / QA | p95と移行継続性の試験で、計測の母集団・時点や判定式が不足 | [TC-004/021](../testing/test-case-records.md)に外部HTTPと内部区間、p95差分、UTC時刻、連続失敗の測り方を記録した。 |
| Medium・Low / Code | 複数文書から要件を同時削除できる。短い誤記、リンクのtitle、依存リンク欠落、同名テストを検出できない | [静的チェッカー](../../scripts/verification/phase0-consistency.py)の要件集合・リンク・AST検査を更新した。 |
| Medium・Low / Cost | 月間時間・接続点数が複数箇所でずれ得る。RDS削除時のバックアップ保持方針が不明 | [コストと保持](../cost/estimate.md)に承認済みmanual snapshotと削除時の既定を記載し、月間時間・endpoint数の照合を追加した。 |

修正前に5件の回帰が失敗したことを確認した。COMPLETE分岐の副作用、TC-037のrequest event記載、短い要件参照、月間時間、Markdownタイトルが対象。修正後の静的チェックはAWS動作の証明には使わない。

## 2026-11-29 修正候補 6b0ccf7 の独立再レビュー

開始記録は03:51 UTC。対象は `e2839f1..6b0ccf75eb045d577e4daa020752edaba205af99` と直接依存文書。各役の確認時刻または報告時刻を用いた。集約前 Critical 0 / High 0 / Medium 10 / Low 4。手動再送の上限迂回に関する既報Highは解消。SecurityとSREのESM権限指摘は同一原因。

| 役割 | 確認時刻 UTC | 既報の確認と追加対応 |
|---|---|---|
| Architect | 03:55:07 | method ARN、envelope層、上限の単位の既報4件を解消確認。 |
| SRE | 03:55:38 | 上限、counter初期化、分岐、更新責務の既報4件すべて解消確認。追加で必要になったESM権限と所有者引継ぎを、IAM/Runbook/TC-029に反映。 |
| Security | 確認開始03:52:02、完了時刻未記録 | freezeの信頼境界を確認。現行差分・到達可能履歴のヒューリスティック走査で機密値の一致なし。ESM権限をSRE指摘と統合。直接更新による再送上限の迂回を防ぐため、承認済みの保護workflowに更新権限を限定。 |
| Code | 03:58:35 | 固定要件集合・同名検出の改善を確認。全Invariant依存先、番号の重複、予約前副作用、実行対象のTestCase、小文字ID、Markdown括弧と変異前Greenの検査を追加。 |
| QA | 03:56:02 | p95判定、移行時刻、eventの拒否層を確認。strategyにTC-037境界をそろえ、TC-029の同一recoveryId再開の合否と、TC-004/021の回帰を追加。 |
| Cost | 03:54:09 | 現行費用の整合とsnapshot保持方針を確認。endpoint数量のNetwork/ADR/見積間照合と、数量×単価×時間の検算を追加。 |

レビューは設計、文書間整合、静的回帰を対象とする。実AWSの権限・切替・性能・費用、保護workflow実装は後続Phaseの証跡で判定する。

## 2026-11-29 追加対応の確認（ed6d7db）

対象は `6b0ccf7..ed6d7db04df2f7ff2fdcf27b72968ae742e0034f`。Costは指摘なし。SRE/Securityは、同じEnvironmentの別workflowが再送Roleを取得できる信頼境界の不足（High）およびqueue in-flightの停止条件（Medium）を指摘。Code/QAは、Lambda⑥の413応答を静的回帰が検出しない点（Medium）を指摘した。

再利用workflowの参照をIAMの `job_workflow_ref` 条件で完全一致させ、`aud`、`sub`、`ref`、Environment承認と組み合わせる設計に修正した。旧候補では同じEnvironmentの別workflowを拒否する条件が不足していた。実装Phaseで正規workflowと別workflowの双方を用いてRole引受を検証する。Runbookのin-flight条件とTC-037の413を静的回帰に追加した。
