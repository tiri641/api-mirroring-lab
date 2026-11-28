# 運用Runbook一覧（Phase 0）

## デプロイ

1. PR Gate（lint/type/unit/integration/contract/CDK synth/Docker/audit）を確認。
2. ECRへcommit SHA imageをpush。
3. UAT EnvironmentでCDK/ECS/Lambdaを更新。
4. Health/contract/E2E smokeを実行。
5. Production Environment承認後、ECS rolling更新とLambda Alias 10%を開始。
6. 5分CloudWatch観測。失敗ならAliasを旧Versionへ、ECSはCircuit Breaker/旧task definitionへ戻す。
7. 成功なら100%へ切替え、Version/画像SHA/結果を記録。

## フェイルオーバー

- `api.example.internal`のDNS回答、Primary/Secondary個別health、ALB healthy host、API Gateway/Lambda errorsを確認。
- Primaryだけの障害ならSecondaryへ切替え、サービスAの新規TCPでprod応答を確認。
- Secondaryも不健全ならDNS切替では復旧しない。本番サービス障害としてService B/ECS/RDSを調査。
- 既存TCP/Keep-Aliveは移送されない。RTO証跡に含める。

## フェイルバック

- Primaryのprobeが一定時間安定し、Lambda/API Gateway/Prod ALBのhealth、5xx、latencyを確認。
- 初期運用は手動承認でfailback。自動failbackはhold-down状態を設計してから。
- DNS回答、TLS、auth、正常CRUDを確認してからmirroringを再開。

## DLQ/Failure Queue再送

1. `correlationId`, `requestId`, `idempotencyKey`, `resourceKey`, failureTypeを確認。
2. 原因が除去され、現行schema/masking key versionと互換であることを確認。
3. 同一MessageGroupの後続処理を確認/停止。
4. 承認されたoperator Roleでmasked messageだけを低速再送。
5. UAT DBとCloudWatchで業務結果と重複なしを確認。
6. 再送結果と判断理由を監査記録へ残す。

## ミラー停止・再開

- 停止: AppConfig `sqsEnqueueEnabled=false` → 伝播確認 → Event Source Mapping disable → in-flight確認。
- 再開: mask policy/Secret/queue age/DLQを確認 → AppConfig ON → 伝播確認 → Mapping enable → 低流量で確認。
- 個人情報漏えい疑いではSQS登録とUAT転送を両方止め、既存queue/DLQを削除せず保全する。

## 削除

1. mirroring停止、queue/DLQの保全と必要な証跡取得。
2. ECR images、CloudWatch logs、S3 artifacts、RDS snapshotの保持判断。
3. Scheduler/EventBridge、Route 53 records/PHZ、Private API custom domain/association、VPCE、Peeringを依存順に削除。
4. ECS/ALB/RDSを削除。RDS final snapshotの有無を承認済み手順で決める。
5. Cost Explorer/Budgetsで翌日以降の残存課金を確認。

