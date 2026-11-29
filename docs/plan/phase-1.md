# Phase 1 実装計画

## 目的と範囲

ローカルでService AからService B Prodへの直接CRUDを実証し、PostgreSQL、テスト、CI、性能ベースラインとService A固定の証跡を整える。AWSリソース操作、デプロイ、ミラーリングとUATは対象外。

## 実施順序

1. 着手中: API契約、DB、認証、冪等性、競合のテストをRedから実装する。
2. Service AのCRUDと直接連携をRed/Greenで実装し、実PostgreSQLとブラウザで確認する。
3. 直接連携確認後にService Aと契約のfreeze manifestを作り、保護baseを用いたCI検証を追加する。
4. ローカル性能を測定し、環境、条件、成功数、エラー数と分位値を記録する。
5. 全検証、整合性matrixとchecker mutation検証を行い、固定した候補SHAをコード・セキュリティ・テストの独立エージェントがレビューする。指摘修正後は新SHAを再レビューする。
6. 日本語PRを作成し、必須チェックとレビューを通過したらマージする。

各主要機能の意図したRedとGreenのコマンド、結果、コミットを記録する。実行できない検証は未実施として報告する。
