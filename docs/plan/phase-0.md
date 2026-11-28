# Phase 0 開発計画

## 目的

実装前に、要件、AWS制約、DNS/TLS、ネットワーク、コスト、TDD、レビュー、移行境界を文書化し、ユーザー承認可能な設計案を作る。

## 完了条件

- 既存リポジトリ調査結果と、Phase 0開始時点のリモート空リポジトリ/未初期化ローカルGitの記録。
- `AGENTS.md`と役割契約の作成。
- 要件/トレーサビリティ/基本設計/詳細設計/ADR/テスト/コスト/運用文書。
- AWS公式資料による実現可能性と制約の確認。
- Architect/Security/SRE/Costの独立レビューと指摘記録。
- Critical/Highを解消または「Phase 1開始前の承認待ち」として明記。
- AWSリソース操作、実装、負荷試験、障害試験を実施していないことの明記。

## Phase 1以降のGate

| Phase | 主成果 | 開始Gate |
|---|---|---|
| 1 | Service A/B Prod、CRUD、DB、baseline、Service A freeze | Phase 0設計承認、AWS利用方針承認 |
| 2 | 3 VPC、ECS、ALB、RDS、Secrets、Private DNS | Phase 1 freeze hash、CDK Assertions |
| 3 | Private API、Lambda①、Prod同期、contract | auth/TLS/DNS設計承認 |
| 4 | UAT、mask、SQS FIFO、Lambda②、DLQ、idempotency | Red/Green integration |
| 5 | AppConfig、metrics、alarms、Dashboard、runbook | security/SRE review |
| 6 | Lambda③、Scheduler、Private Health Check、failover | AWS実験承認、RTO計測計画 |
| 7 | OIDC、ECR、CDK deploy、ECS/Lambda rollback | production Environment approval |
| 8 | E2E、performance、resilience、security/SRE/cost review | AWS負荷/障害試験承認 |
| 9 | 報告、残課題、削除、docs final | TC-001〜027の実施結果 |

## 未解決の承認事項

1. 月額3,000円を暫定予算として維持するか、AWS常時稼働を別予算にするか。今回の候補は、ALBの必須2AZを残し、RDS Single-AZ・Endpoint 1AZとする低コスト検証プロファイル。
2. ラボ証明書をACMへimportするか、AWS Private CAの固定費を許容するか。
3. RTO 1分の自動切替をPrivate Endpoint Health Check候補で実測するか、2分以上を受容するか。
4. POSTでclient-generated user ID / stable Idempotency-Keyを必須にできるか。
5. リモートリポジトリは確認済み（公開・`main`・サイズ0・参照なし）。ローカルの`.git`がGit管理ディレクトリとして認識されないため、最初のローカル初期化・コミット・pushをどの環境で実施するか。
6. Private Endpoint Health Checkの3 AZ Health Check Sourceを許容するか、2 AZ + CloudWatch Alarm方式を採るか。
