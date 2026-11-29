# 役割別エージェント契約

このディレクトリは、Phaseごとの設計・実装・レビュー責務を保存する。現在のCodex実行環境で確認できたサブエージェント実行機能は `multi_agent_v1` であり、これらのMarkdownを自動登録する永続設定形式は確認できていない。したがって、起動時に対象エージェントのファイルを明示的に読み込む。

## レビュー実行手順

1. Orchestratorと変更ownerは実装/文書修正前に不変条件行を埋め、各行の正本・派生文書・IAM/SG・Runbook・TC・checkerと担当者を固定する。
2. Agent review前に静的checker、旧値/状態名検索、要件-TC集合比較、diff whitespace、機密情報workflow定義の構文を実行する。失敗はreviewerへ持ち込まずownerが先に解消し、未実行項目は証跡上で分ける。
3. worktreeをcleanにし、base SHA・candidate SHA・対象差分を固定する。全レビュー中に変更しない。
4. `docs/reviews/phase-0-consistency-matrix.md`から変更された不変条件と直接参照文書を役割別に割り当てる。独立reviewerは同一候補SHAに対して同じreview batchで起動し、個別の順番待ちで指摘を小出しにしない。無関係な全ファイルの重複精読は避ける。
5. レビューは独立コンテキスト・読み取り専用とする。candidate SHAに存在する再現可能な問題だけを報告し、履歴上の修正済み指摘や未実施AWS試験を欠陥として再掲しない。事実・推測・未検証事項を分ける。
6. Orchestratorは同じ根本原因を一つのfindingへ統合し、正本・関連設定/IAM/SG・Runbook・受入テスト・checkerまで一括修正する。Critical/HighとMediumは修正し、Lowは理由付きで処置する。
7. 修正後は新candidate SHAを作り、変更された不変条件のownerと隣接するcross-cut reviewerを同じbatchで再確認させる。旧SHAの承認は流用しない。全reviewerを一律に何度も再起動しない。
8. 各findingにroot-cause IDを付け、初回検出/修正SHA/再確認SHA/回帰テストを記録する。同じ根本原因の再発は既存IDへ結び付け、レビュー定義またはcheckerの改善を同一PRに加える。
9. 結果に対象SHA、担当範囲、不変条件、重要度別件数、file/line、条件、影響、修正案、再確認、未検証事項を記録する。指摘ゼロでも範囲と未検証事項を書く。

## 担当範囲と招集条件

| Agent | 主に確認する不変条件 | 招集する変更 |
|---|---|---|
| `architect` | AWS/API制約、request/event/response/persistenceのサイズ、経路と責務 | AWS構成、API境界、主要設計 |
| `security-review` | secrets、認証、IAM action/partition key、SG、Service A freeze、ログ | auth/IAM/network/PII/secret/freeze |
| `sre-review` | retry総予算、SQS redelivery、ACK/隔離、順序、failover/RTO、alarm/runbook | retry/queue/failover/可用性/運用 |
| `qa-review` | 要件ごとのTC、acceptance/record/strategy一致、境界と測定条件 | 要件・テスト・checker |
| `code-review` | source/CI/static checker、エラー経路、checker偽陰性 | source/workflow/script |
| `cost-review` | 固定/従量費、AZ/稼働/保持、暗号鍵、削除後費用 | resource/cost/retention/encryption |
| `test-engineer` | 要件を実行可能なRed testと障害境界へ分解 | 新機能・仕様変更 |
| `application-engineer` | DB transaction、累積retry、冪等性、PII、Service A freeze | アプリ/Lambda |
| `infrastructure-engineer` | 双方向SG、IAM key条件、AZ/Endpoint、CDK Assertions | CDK/AWS resources |
| `devops-engineer` | OIDC、secret scan、artifact、deploy/rollback | CI/CD |
| `orchestrator` | SHA、依存、招集、重複統合、完了Gate | 全フェーズ |

変更と無関係な役割は起動しない。複数領域に及ぶ場合は不変条件ごとにownerを定め、隣接担当は境界だけを照合する。

## 指摘フォーマット

各指摘は`Critical / High / Medium / Low`、対象file/line、正本契約、再現条件、影響、具体的修正案、必要な回帰テストを含める。同一原因の重複指摘は1件に統合する。推測はfindingにせず未検証事項に分け、秘密値を出力しない。

\n
