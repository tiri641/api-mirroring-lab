# Phase 0 開発計画

## 目的

実装前に、要件、AWS制約、DNS/TLS、ネットワーク、コスト、TDD、レビュー、移行境界を文書化し、ユーザー承認可能な設計案を作る。

## 現在の作業

- 2026-11-29時点の固定候補 `c8ea527931e8b729401df2854cce362d5a939722` を、Architect、Security/機密情報、SRE、Cost、Code、QAの6役が同じbase `557fd0d6ea295ae2c1826c0ef7887feb59643499` からの全差分でレビューした。指摘はCritical 0、High 0、Medium 10、Low 6（重複統合後）。Costは指摘なし。詳細と処置はレビュー記録へ追記する。
- 今回の修正範囲は、Private APIのheader値8,000-byte/URL 8,192-character境界、PoCを必須とするDNS cutover gate、Lambda⑥のCloudWatch Logs endpoint限定egress、manual Group reopen counterの原子的予約、性能計測の分解、migration継続性の証跡、およびチェッカーの偽陰性である。
- 修正を始める前に、各findingを再現するmutation regressionを追加し、既存checkerが安全側契約の欠落を検知しないRedを確認する。正本、IAM/SG、Runbook、受入台帳、test strategy、consistency matrix、checker、agent契約をInvariant単位で一括更新し、旧値・欠落・不正入力を個別に検知できることを確認する。
- レビューの抜けを防ぐため、整合性表を実装可能な不変条件台帳として拡張し、静的チェッカーは集合一致だけでなく要件IDの一意性、完全なID token境界、個別の受入/record/strategy条件、APIのAWS quota数値、Lambda egress/IAM/運用gateを検査する。レビューは同一candidate SHAの固定batchで実施し、指摘集約後に変更Invariantだけを新SHAで再確認する。
- `.github/agents/README.md`と役割別契約を今回の見落としに合わせて更新する。全役が同じ48ファイルを重複精読するのではなく、同じ不変条件台帳から担当範囲と隣接契約を割り当て、Cost等の専門レビューは変更範囲に応じて起動する。指摘は行・発生条件・影響・修正案・関連契約/TCを必須にし、レビュー中の差分を固定する。
- 過去のレビューbatch所要時間は記録がなく、遡及推定しない。今回以降はcandidate/base SHA、batch開始/完了UTC、役割別所要時間、finding数、初回検出から再確認までの回数をレビュー記録へ残す。
- 文書修正後に静的チェッカー、mutation regression、Service A freeze validator、Markdown diff、secret-scan workflow YAMLを確認する。レビュー対象SHA、役割、Critical/High/Medium/Low、根本原因、対応、再レビュー結果を記録し、全差分を独立レビューする。レビュー中は差分を固定し、変更後は影響役へ同一batch・新SHAで再レビューを依頼する。
- Critical/High 0、Mediumを修正または理由付きで解消、Lowを処置、実施していないテストを未実施と記録した後、既存PR #1を更新し、依頼済みのPR mergeまで確認する。
- Phase 1実装、AWSリソース作成、AWS上の負荷/障害試験は行わない。

## 完了条件

- 既存リポジトリ調査結果と、Phase 0開始時点のリモート空リポジトリ/未初期化ローカルGitの記録。
- `AGENTS.md`と役割契約の作成。
- 要件/トレーサビリティ/基本設計/詳細設計/ADR/テスト/コスト/運用文書。
- AWS公式資料による実現可能性と制約の確認。
- Architect/Security/SRE/Costの独立レビューと指摘記録。
- Critical/Highを解消または「Phase 1開始前の承認待ち」として明記。
- AWSリソース操作、実装、負荷試験、障害試験を実施していないことの明記。

## Phase 1以降のGate

| Phase | Entry Gate | Exit Gate / 証跡 |
|---|---|---|
| 1 | Phase 0設計承認、AWS利用方針承認 | Service A/B Prod、CRUD、DB、baseline、freeze manifest、Red/Green証跡 |
| 2 | Phase 1 freeze manifest、CDK設計 | 3 VPC、ECS、ALB、RDS、Secrets、Private DNS、CDK Assertions/synth |
| 3 | auth/TLS/DNS設計承認、payload guardのContent-Length PoC計画 | Private API、Lambda⑥ REQUEST authorizer、Lambda①、Prod同期、contract test。PoCで2 MiB境界を実証できるまでService A接続先を切り替えない |
| 4 | Phase 3 contract、Red test | UAT、mask、SQS FIFO、Lambda②、DLQ、idempotencyのGreen証跡 |
| 5 | security/SRE review | AppConfig、metrics、alarms、Dashboard、runbook、alarm test |
| 6 | AWS実験承認、RTO計測計画 | Lambda③ health probe、Lambda⑤ DLQ guard、Scheduler、CloudWatch metric health check、failover/failback実測 |
| 7 | production Environment approval | OIDC、ECR、CDK deploy、ECS/Lambda rollback、TC-031同一image digest昇格の検証 |
| 8 | AWS負荷/障害試験承認 | E2E、performance、resilience、security/SRE/cost review |
| 9 | TC-001〜TC-037の全結果 | 報告、残課題、削除、docs final。未実施は完了扱いにしない |

## 未解決の承認事項

1. 月額3,000円を暫定予算として維持するか、AWS常時稼働を別予算にするか。今回の候補は、ECS/RDS/Interface Endpointを1 AZ・各ECSサービス1 taskへ絞り、ALBだけ必須の2 AZ subnetを残す低コスト検証プロファイル。選択AZ障害時は全体停止する。
2. ラボ証明書をACMへimportするか、AWS Private CAの固定費を許容するか。
3. 1分SchedulerからのCloudWatch metric health check切替でRTO 1分を要求し続けるか。スケジュール・metric取り込み・DNS/client cacheにより保証できないため、Phase 6の実測値で受容水準を決める。
4. POST/PUT/DELETEでclient-generated user ID / stable Idempotency-Keyを必須にできるか。Phase 1では必須化を採用候補とし、不可なら対象routeをミラー対象外にする。
5. GitHub remote、作業branch、PR #1は作成済み。現在の設計修正を同PRへ追加commit/pushし、レビューとmergeを確認する。
6. Labの2 AZ構成ではCloudWatch metric health check方式を採用候補とする。Private Endpoint Health Checkへ変更する場合は3 AZ Health Check Sourceと、CloudWatch metric health checkとの併用不可を踏まえた別設計・費用承認を行う。
