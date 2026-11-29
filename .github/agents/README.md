# 役割別エージェント契約

このディレクトリは、Phaseごとの設計・実装・レビュー責務を保存する。現在のCodex実行環境で確認できたサブエージェント実行機能は `multi_agent_v1` であり、これらのMarkdownを自動登録する永続設定形式は確認できていない。したがって、起動時に対象エージェントのファイルを明示的に読み込む。

## レビュー実行手順

### 変更中

1. Orchestratorとownerは最初に`docs/reviews/phase-0-consistency-matrix.md`のInvariant IDを選び、各Invariantについて正本、依存文書、IAM/SG、状態遷移、Runbook、受入台帳、個別TC、checkerを依存リストへ書く。新しい指摘には新IDを割り当てる。
2. 変更前にInvariantの上限/下限、状態、所有者、失敗窓、永続化点、ACK/副作用点を列挙する。カウンタは論理操作/HTTP送信/Lambda実行/SQS配信/manual replayを、サイズはraw body/serialized event/queue attributes/DB itemを別々に扱う。どの値をどの証跡で検証するかを先に決める。
3. 仕様・設計を直す前に、checkerのmutation regressionへ「このInvariantを壊す変異」を追加し、基準状態Green→変異後Redを確認する。テストhelperはmutation前に基準状態がGreenであることを必須にする。文書だけの変更でも、TC境界とcheckerの期待値を同じInvariant IDへ結びつける。
4. Invariant IDごとに単一ownerを置き、同じファイルを同時編集しない。ownerが正本から派生文書へ更新し、checker、mutation regression、対象テスト、旧値検索を実行する。基準状態の失敗やmutationの誤検出はレビュー前に解消する。

### 候補固定とレビュー

5. 変更が揃った後、テスト・checkerを実行してcommitする。branch/worktreeがcleanであることを確認してからbase SHAとcandidate SHAを記録する。
6. 固定したsnapshot上で`git diff --check <base SHA> <candidate SHA>`、checker、機密情報scan、旧値検索を再実行し、実行コマンドと結果を記録する。これらはcandidate SHAの証拠であり、別のworktree/index差分で代用しない。
7. `docs/reviews/phase-0-consistency-matrix.md`から変更Invariant IDと隣接境界を役割別に割り当てる。各reviewerに担当Invariant、対象ファイル、境界/失敗窓、重複確認先を明示する。独立reviewerは同じcandidate SHAを同一review batchで読む。レビュー開始後はworktreeを変更しない。
8. Reviewerは独立コンテキスト・読み取り専用で、割当Invariantの全依存先と上限/上限+1、状態遷移、失敗/timeout/crash窓、認証/権限を一度のパスで確認する。レビューの小分け提出は禁止し、findingはcandidate SHAにある再現可能な問題だけをまとめて提出する。修正済み履歴や未実施AWS試験を欠陥として再掲せず、事実・推測・未検証事項を分ける。

### 指摘処理

9. Orchestratorは同じ根本原因を一つにまとめ、findingにInvariant ID、file/line、再現入力、期待/実際の差、影響範囲、修正案、回帰テストを付ける。正本・依存文書・IAM/SG・Runbook・受入テスト・checkerを同じ変更セットで直す。
10. 修正前にfindingの説明どおりのmutation/failing testが再現することを確認する。修正後は同じ回帰がGreen、従来の回帰もGreenであることを確認する。再現しない指摘は修正せず、根拠を付して誤検出/未検証として分類する。
11. 修正後は新候補SHAを固定し、変更したInvariant IDのownerと隣接cross-cut reviewerだけを同一batchで再確認する。旧SHAの承認は流用せず、影響しない役割を機械的に再起動しない。
12. 各findingにroot-cause ID、初回検出SHA、修正SHA、再確認SHA、回帰テストを記録する。同じ原因が再発したらレビュー手順、担当Agent指示、mutation regressionを同じPRで改善する。
13. Critical/Highが0件であることを確認する。Mediumは修正し、Lowは理由を記録する。指摘ゼロでも対象SHA、Invariant ID、確認範囲、実施コマンド、未検証事項を残す。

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

## 時間とレビュー品質の記録

- 各batchは開始時刻、全員の完了時刻、candidate SHA、base SHA、役割ごとの所要時間をUTCで記録する。過去の時刻を推定で埋めず、未記録は未記録とする。
- 初回の全体レビューと修正後の対象Invariant再レビューを区別し、同じ変更を別SHAで読み直す理由を記録する。
- Reviewerは割当Invariantの正本・全依存先・テストstrategyを確認し、「確認したファイル」「未確認境界」「finding総数」を一度に返す。
- Orchestratorは初回検出から修正・再確認までの回数と経過時間、追加した回帰guardをroot-cause単位で記録する。同じ原因が再発した場合はAgent契約とmutation testの両方を改善する。

状態を持つ手順のレビューでは、全分岐の入口、共通ゲート、書込み、ACK、再開を順番に並べ、上限到達・状態不明・各副作用直後の中断を一緒に追う。例えば手動再送はCOMPLETEと未完了の両方に同じ枠が適用されることを最初に確認する。レビュー結果を集約してから正本と依存先を一括で直し、再確認は変更した契約とその隣接箇所に絞る。
