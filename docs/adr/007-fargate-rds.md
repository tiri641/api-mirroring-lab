# ADR-007 ECS FargateとRDS PostgreSQL

## 決定案

サービスA/BはECS Fargate、DBはRDS for PostgreSQL、サービスBのHTTPはInternal ALBとする。サービスBの新規実装はFastify + `pg` + SQL migrationを候補とする。

## 理由

既存リポジトリが空であり、Node.js/TypeScriptで軽量なHTTP境界と明示的なSQL transactionを学習しやすい。ORMの抽象化を増やさず、PostgreSQL契約・idempotency・migrationを直接テストできる。

## トレードオフ

Fargate/ALB/RDSは常時稼働固定費が大きく、月3,000円には合わない。Phase 1はDocker/Testcontainers、AWS検証は短時間稼働を基本にする。実運用の可用性要件ではMulti-AZやバックアップ/復元試験を追加する。

\n
