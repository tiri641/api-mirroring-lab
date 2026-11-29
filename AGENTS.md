# api-mirroring-lab 開発規約

## プロジェクト概要

外部サービスAからサービスB本番へ送信されるAPIを、Private API GatewayとLambda①で受信し、本番応答を同期返却しながら、個人情報をマスキングしたリクエストをSQS FIFO経由でサービスB UATへ非同期転送する学習用基盤である。

Phase 0では設計・実現可能性調査・レビュー文書だけを扱う。Phase 1以降の実装とAWSリソース作成は、設計レビュー後にユーザーが承認してから開始する。

## アーキテクチャの前提

- 共通VPC `10.0.0.0/16`、本番VPC `10.1.0.0/16`、UAT VPC `10.2.0.0/16`を暫定CIDRとする。既存環境との重複確認後に確定する。
- 共通VPCと本番VPC、共通VPCとUAT VPCを個別のVPC Peeringで接続する。本番VPCとUAT VPCは接続しない。
- Private API GatewayはAPI Gateway用Interface VPC Endpointから利用し、Private Hosted ZoneのDNS名をサービスAの接続先にする。
- Route 53 FailoverでPrimaryを中継基盤、Secondaryを本番Internal ALBとする。これはDNS切替であり、既存TCP接続を移送する機能ではない。
- サービスB本番とUATは同一コードベース、別ECSサービス・別RDS・別認証情報で分離する。

## 最重要制約

- サービスAのコードは、Phase 1で直接連携を確認して固定した後、Phase 2以降変更しない。ミラーリング処理をサービスAへ追加しない。
- 本番同期連携を常に優先する。マスキング、AppConfig、SQS、UAT、Lambda②の失敗は本番レスポンスを壊さない。
- SQSにはマスキング済みデータだけを登録する。認証失敗リクエストはUATへ送らない。
- AWS CodeDeploy、長期AWSアクセスキー、独自ドメイン購入、承認なしのAWS作成・変更・削除・負荷試験・障害試験を禁止する。
- `cdk bootstrap`、`cdk deploy`、`cdk destroy`、GitHubへのpush、本番デプロイはユーザー承認なしに実行しない。
- 実際の個人情報、認証トークン、秘密鍵、DBパスワードをコード・ログ・テスト証跡へ入れない。

## TDDルール

主要機能はRed → Green → Refactorで進める。実装前にテストを作成し、意図した失敗を確認する。重要な結合処理はモックだけで完了扱いにせず、PostgreSQL/Testcontainers、CDK Assertions、API契約、Playwrightを適切に組み合わせる。実行していないテストを成功と報告しない。

## エージェント運用

- 現環境で確認できた実行機能は `multi_agent_v1`。Architect、Security、SRE、Costなどのレビューは独立コンテキストで起動する。
- `.github/agents/*.agent.md` は役割契約をリポジトリへ保存するための文書であり、実行時にはプロンプトで対象ファイルを明示する。
- `.agents` と `.codex` は現在の実行環境で読み取り専用であり、未確認のCodex設定形式を作成しない。
- レビュー指摘はCritical / High / Medium / Lowで分類し、Critical/Highが残る状態を完了扱いにしない。
- レビュー前に `docs/reviews/phase-0-consistency-matrix.md` のStable Invariant ID、正本、依存文書、TC、回帰guardを更新する。数値は「raw body / serialized event / queue / DB item」、回数は「logical operation / HTTP / Lambda invocation / SQS receive / manual replay」のように別レイヤで記録する。
- checker mutation testはまず変更前snapshotがGreenであることを確認し、選んだInvariantを壊す変異で意図した検査がRedになることを確認する。テスト自体が基準状態の失敗で落ちる場合はレビュー開始前に直す。
- 変更をcommitしてclean worktreeのcandidate SHAを固定し、同じSHAの完全差分を影響役割が一括レビューする。レビュー中は変更しない。指摘はInvariant ID、該当行、再現条件、期待との差、影響、修正案、回帰確認を必須にする。
- 同じroot causeの指摘が再発したら、設計修正だけでなく該当 `.github/agents/*.agent.md`、matrix、mutation regression、static checkerを同じ変更で改善する。旧SHAの承認を新SHAへ流用しない。

## コード・文書規約

- TypeScript strict、ESLint、Prettierを使用する。API境界・AWS SDK境界・DB境界は型を明示し、ユーザー入力から転送先を指定できる設計を禁止する。
- 構造化JSONログを使い、Correlation ID、routeTemplate、status、duration、errorTypeを記録する。生のPII、トークン、ボディ、レスポンスを出力しない。
- 重要な設計判断は日本語ADRに記録する。図はMermaidで管理し、実装・設定・Runbookの変更時は関連文書を同じ変更で更新する。

## テスト実行方法（Phase 1以降）

標準コマンドは `npm ci`、`npm run lint`、`npm run format:check`、`npm run typecheck`、`npm test -- --coverage`、`npm run test:integration`、`npm run test:contract`、`npm run test:e2e`、`npx cdk synth` とする。実際のスクリプトはPhase 1で確定し、READMEとCIへ反映する。

## デプロイ・運用ルール

- GitHub Actions OIDC、対象リポジトリ/ブランチ/Environmentに限定したIAM Role、ECRのコミットSHAタグを使用する。
- ECSは標準ローリング更新、ヘルスチェック、Deployment Circuit Breakerを使う。LambdaはVersion/Aliasのweighted routingをGitHub ActionsとCloudWatch確認で制御し、CodeDeployは使わない。
- DBマイグレーションは後方互換なExpand/Contractを基本とし、破壊的操作と実DB変更は承認を得る。
- AWS Budgetsは通知であり、費用上限を保証しない。検証終了時はRunbookに従ってスナップショット・ログ保持・残存課金を確認する。

## 完了条件

設計承認、実装・テスト・レビュー証跡、非機能測定、障害試験、コスト評価、運用手順、サービスA固定の検証、Critical/High指摘ゼロが揃うまでプロジェクト完了としない。Phase 0は設計レビュー承認待ちをもって完了とする。
