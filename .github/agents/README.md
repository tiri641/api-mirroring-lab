# 役割別エージェント契約

このディレクトリは、Phaseごとの設計・実装・レビュー責務を保存する。現在のCodex実行環境で確認できたサブエージェント実行機能は `multi_agent_v1` であり、これらのMarkdownを自動登録する永続設定形式は確認できていない。したがって、起動時に対象エージェントのファイルを明示的に読み込む。

レビューエージェントは原則読み取り専用とし、実装コードを直接修正しない。指摘は対象ファイル/行、重要度、問題、発生条件、影響、修正案、修正後の検証結果を含める。

標準の設計レビュー招集セットは次のとおり。

1. `architect.agent.md`
2. `security-review.agent.md`
3. `sre-review.agent.md`
4. `cost-review.agent.md`

実装Phaseでは、変更範囲に応じて `test-engineer`、`application-engineer`、`infrastructure-engineer`、`devops-engineer`、`code-review`、`qa-review` を追加する。

