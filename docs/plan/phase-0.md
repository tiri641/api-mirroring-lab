# Phase 0 開発計画

## 目的

実装前に、要件、AWS制約、DNS/TLS、ネットワーク、コスト、TDD、レビュー、移行境界を文書化し、ユーザー承認可能な設計案を作る。

## 現在の作業

- 直近の6役レビューで指摘されたSQS MaximumConcurrency、DLQ visibility timeout、probeとguardの競合、Prod/UAT OpenAPI境界、phone token長、OIDC、Bearer rotation、コスト表記、トレーサビリティ、受入条件を一括修正する。
- AWS公式仕様を根拠に設定値を確定し、正本から受入台帳・設計書・Runbook・整合性表へ一方向に照合する。
- 静的整合性確認の後、固定したcommitの完全な差分を独立レビューへ渡す。レビュー対象SHA、担当範囲、指摘、処置、再レビューSHAを記録する。
- Critical/Highがなく、残すMediumに根拠と対応方針があること、実施していない試験が未実施と記録されていることを確認後、既存PR #1へ反映する。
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
| 3 | auth/TLS/DNS設計承認 | Private API、Lambda①、Prod同期、contract test |
| 4 | Phase 3 contract、Red test | UAT、mask、SQS FIFO、Lambda②、DLQ、idempotencyのGreen証跡 |
| 5 | security/SRE review | AppConfig、metrics、alarms、Dashboard、runbook、alarm test |
| 6 | AWS実験承認、RTO計測計画 | Lambda③ health probe、Lambda⑤ DLQ guard、Scheduler、CloudWatch metric health check、failover/failback実測 |
| 7 | production Environment approval | OIDC、ECR、CDK deploy、ECS/Lambda rollback、TC-031同一image digest昇格の検証 |
| 8 | AWS負荷/障害試験承認 | E2E、performance、resilience、security/SRE/cost review |
| 9 | TC-001〜035の全結果 | 報告、残課題、削除、docs final。未実施は完了扱いにしない |

## 未解決の承認事項

1. 月額3,000円を暫定予算として維持するか、AWS常時稼働を別予算にするか。今回の候補は、ECS/RDS/Interface Endpointを1 AZ・各ECSサービス1 taskへ絞り、ALBだけ必須の2 AZ subnetを残す低コスト検証プロファイル。選択AZ障害時は全体停止する。
2. ラボ証明書をACMへimportするか、AWS Private CAの固定費を許容するか。
3. 1分SchedulerからのCloudWatch metric health check切替でRTO 1分を要求し続けるか。スケジュール・metric取り込み・DNS/client cacheにより保証できないため、Phase 6の実測値で受容水準を決める。
4. POST/PUT/DELETEでclient-generated user ID / stable Idempotency-Keyを必須にできるか。Phase 1では必須化を採用候補とし、不可なら対象routeをミラー対象外にする。
5. GitHub remote、作業branch、PR #1は作成済み。現在の設計修正を同PRへ追加commit/pushし、レビューとmergeを確認する。
6. Labの2 AZ構成ではCloudWatch metric health check方式を採用候補とする。Private Endpoint Health Checkへ変更する場合は3 AZ Health Check Sourceと、CloudWatch metric health checkとの併用不可を踏まえた別設計・費用承認を行う。
