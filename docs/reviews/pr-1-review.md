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
