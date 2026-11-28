# Phase 0 設計レビュー記録

## 対象と前提

> **履歴の扱い:** 以下の初回・二次レビュー表は当時の設計スナップショットの履歴であり、現在の設計承認ではない。Route 53 health check方式、コスト値、IAM/SGなどは後続の設計修正で変わっている。最終状態は末尾の「最終同一差分レビュー」で記録し、古い指摘の対応文は現行仕様の正本として参照しない。

- 対象: ユーザー提示の要件、Phase 0で追加した設計文書一式。
- 既存コード/既存CDK/既存テスト: なし。Phase 0開始時点（2026-11-29）の指定リモートリポジトリは公開されているが、サイズ0・`main`の参照なし。作業ディレクトリの`.git`もGitリポジトリとして認識されなかった。現在はPR #1のブートストラップ後である。
- AWS操作・テスト・負荷試験・障害試験: 未実施。
- レビュー方法: `multi_agent_v1`でArchitect、Security、SRE、Costを独立コンテキストで起動し、設計へ反映した。
- PR修正後にArchitect、Security、SRE、Cost、Code/QAの二次レビューを独立起動した。二次レビューではCritical/Highを含む追加指摘が出たため、Phase 0設計へ反映した。二次レビューもAWS実測ではなく文書静的レビューである。

## レビュー結果サマリ（履歴）

| 役割 | 判定 | 主な指摘 | 反映 |
|---|---|---|---|
| Architect | 条件付き承認 | Private API/DNS/TLSは成立。RTO、証明書、Outboxなしの欠損、stable ID、料金は条件付き | 基本設計、network、ADR、requirementsへ反映 |
| Security | 条件付き未承認 | auth gate、UAT token分離、PII fail-closed、SSRF、OIDC、IAM/SG、Fault Injection境界 | IAM/API/masking/requirementsへ反映。実装前検証が残る |
| SRE | 条件付き未承認 | RTO1分、HTTP×SQS retry乗算、順序、DLQ、timeout budget、failback hold-down、欠損完全保証不可 | retry/observability/runbook/requirementsへ反映 |
| Cost | 条件付き未承認 | 常時HAは月3,000円不可。Endpoint/ALB/RDSが支配的、Private CAは別格 | cost estimate、ADR、phase planへ反映 |

## 重要指摘と対応

### Critical（初回レビュー時点）

| ID | 指摘 | 対応 | 状態 |
|---|---|---|---|
| C-001 | Scheduler 1分×2回とRTO 1分の矛盾 | Schedulerは診断用、Route 53 Private Endpoint Health Checkを自動切替候補。RTOは実測 | 承認/実測待ち |
| C-002 | stable Idempotency Keyがなければ業務冪等性保証不可 | Service Aのclient-generated UUID/Idempotency-KeyをPhase 1契約にし、Idempotency用旧HMAC keyを14日保持 | 設計反映、実装/承認待ち |
| C-003 | 本番優先とSQS登録timeoutの境界不明 | auth→Prod、bounded SQS send、失敗時Prod response継続、fire-and-forget禁止 | 設計反映、実装テスト待ち |
| C-004 | Private domain TLSの証明書選択 | ラボはimport cert、実運用は既存PKI/Private CAを別見積 | 承認待ち |
| C-005 | 月3,000円と常時HA構成の矛盾 | Docker中心 + AWS短時間検証を推奨。今回のAWSはALB必須2AZ・RDS Single-AZ・Endpoint 1AZの低コストプロファイル、常時HAは別予算 | 承認待ち |

### High

| ID | 指摘 | 対応 |
|---|---|---|
| H-001 | Lambda①並行実行で送信順序を失う | resource key/Group、上流stable ID、DLQ順序制約を明記 |
| H-002 | HTTP retryとSQS receiveの乗算 | `httpAttemptCount`と`sqsReceiveCount`を分離。failure queue送信成功後だけACK |
| H-003 | 4xx再試行 | Permanentをfailure queueへ隔離してACK |
| H-004 | UAT障害分離はSG/IAM/concurrencyも必要 | Lambda role/route/SG、Reserved/MaximumConcurrencyを設計 |
| H-005 | timeout budget不足 | API GW 8s、Lambda① 7s、SQS 250ms hard deadline、UAT retry、visibilityの関係をPhase 4で実装/測定 |
| H-006 | 本番系SPOF | Phase 1でECS task数/RDS Multi-AZ/VPCE AZ冗長性を承認判断 |
| H-007 | failback flap | 初期はmanual failback、stable hold-downをRunbookへ追加 |
| H-008 | 完全な欠損保証不可 | 「ログによる観測可能性」と表現し、Outbox/状態台帳は対象外と明記 |

## 二次レビュー時点の残存Blocker（履歴）

1. 実装前のユーザー承認が必要な6項目（予算、証明書、RTO、stable ID、Git初期化/初回push方針、Health Check Sourceの3 AZ方針）。
2. AWS上のPrivate Custom Domain + imported certificate + ALB共通SANの実証。
3. Route 53 Private Endpoint Health Checkの実証とRTO計測。
4. 東京リージョンの現行Price List/API Calculatorによる再見積。
5. 本番RDS/ECS/Endpointの可用性プロファイル決定。

## レビュー判定

**PLAN_APPROVEDではなく、設計ドラフトをユーザー承認へ提出できる状態。** Phase 1実装開始は、残存Blockerと設計判断をユーザーが承認するまで停止する。ここに記載した旧スナップショットのCritical/High状況は現行差分のレビュー判定に流用しない。

## 検証状態

- Phase 0文書の静的ファイル確認: 実施。
- AWS公式ドキュメント確認: 実施（Private API/Custom Domain、Route 53 Private Hosted Zone/Health Check、VPC Peering、SQS/Lambda、RDS、VPC Endpoint、Fargate/LB/PrivateLink pricing等）。
- TypeScript/Lint/Unit/Integration/CDK synth/Docker build: 未実施（`package.json`、実装、CDKがまだ存在しない）。
- AWSリソース作成/変更/削除、`cdk bootstrap/deploy/destroy`: 未実施。
- リモート確認: 実施（`https://github.com/tiri641/api-mirroring-lab`、公開、`main`、サイズ0、参照なし）。
- Gitブランチ/コミット: Phase 0開始時点では未実施。現在はPR #1の`feat/phase-0-design`でコミット済み。
