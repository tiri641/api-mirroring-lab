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

- `api.example.internal`のDNS回答、Primary/Secondary個別health、ALB healthy host、API Gateway/Lambda errorsを確認する。HA検証ではPrivate Endpoint Health CheckのID・状態・TTLも記録する。
- Primaryだけの障害ならSecondaryへ切替え、サービスAの新規TCPでBearer付き非破壊APIのprod応答を確認する。Service B側の認証結果も記録する。
- Secondaryも不健全ならDNS切替では復旧しない。本番サービス障害としてService B/ECS/RDSを調査。
- 既存TCP/Keep-Aliveは移送されない。RTO証跡に含める。
- RTO測定は同一Common VPCの固定テストクライアントとAmazonProvidedDNS Resolverを使い、障害注入時刻、Health Check unhealthy時刻、DNS回答変更時刻、各ResolverでのPrimary/Secondary回答、TCP接続時刻、Bearer付き`GET /health`のHTTP 200時刻をUTCで記録する。新規TCPを1秒間隔で最大300秒、連続3回HTTP 200かつ業務非破壊応答で復旧と判定し、既存Keep-Aliveは使用しない。

## フェイルバック

- Primaryのprobeが5分以上安定し、Lambda/API Gateway/Prod ALBのhealth、5xx、latencyを確認する。Failover開始/終了時刻、ミラー停止期間、`prodAccepted - sqsSent`差分を記録する。
- 初期運用は手動承認でfailback。自動failbackはhold-down状態を設計してから。
- DNS回答、TLS、auth、正常CRUDを確認してからmirroringを再開。
- failback後は同一Correlation ID/requestIdの二重処理がないこと、Secondaryへの新規流入が止まりPrimaryへ戻ったこと、SQS送信差分とUAT結果を確認する。

## DLQ/Failure Queue再送

1. `correlationId`, `requestId`, `idempotencyKey`, `resourceKey`, failureTypeを確認。
2. 原因が除去され、現行schema/masking key versionと互換であることを確認。
3. `MirrorGroupBlocks`の状態と同一MessageGroupの後続処理を確認/停止。
4. 同一Groupの後続を保留し、承認されたoperator Roleでmasked messageだけを、再送ごとに新しいdeduplication IDを付けて低速再送。1メッセージ最大3回、Group再開ラウンド最大3回を超えたら停止・エスカレーションし、任意queueへの送信は禁止。
5. UAT DBとCloudWatchで業務結果と重複なしを確認。
6. 再送結果と判断理由を監査記録へ残す。

## ミラー停止・再開

- 通常のUATメンテナンス/過負荷はbuffer-onlyとする: 先にEvent Source Mappingをdisableし、`Disabled`を確認してin-flight処理を保全した後、`uatForwardingEnabled=false`を反映する。`sqsEnqueueEnabled=true`は維持する。queue age、保持期限80%/90%、drain ETAを監視し、14日で期限切れになる見込みなら停止継続を再承認する。
- 完全停止（mask不具合、PII疑い、本番性能劣化）: 先にEvent Source Mappingをdisableし、`Disabled`・in-flight保全を確認してからAppConfig `mirroringEnabled=false`、`sqsEnqueueEnabled=false`、`uatForwardingEnabled=false`を反映する。AppConfig取得/検証失敗時も新規SQS登録を停止し、Lambda②は送信せずACKしない。
- 緊急PII停止: 通常停止の伝播を待たず、UAT ALBのLambda② SGからの443 ingressを拒否し、UAT relay tokenをrevoke/disableして新規UAT HTTPを止める。続けてESMをdisableし`Disabled`を確認、in-flightの残数とLambda②実行数を確認してからAppConfig flagをOFFにする。既に確立したHTTP接続は完全中断できないため、停止時刻と未完了requestを記録する。SG/tokenの緊急措置は承認済みoperatorだけに許可する。
- AppConfig invalid/ESM guard失敗: Lambda②が対象ESMを自動disableする。`Disabled`にならない、guard error、またはDLQ増加が続く場合はCriticalとしてUAT ALB拒否を適用し、queue/DLQを保全する。
- 再開: mask policy/Secret/queue age/DLQを確認 → `mirroringEnabled=true`、`sqsEnqueueEnabled=true`、`uatForwardingEnabled=true`を順に反映 → 伝播確認 → 最後にMapping enable → 低流量で確認。実効条件は全flagとAppConfigValidのANDであり、不一致ならOFFを有効とする。
- SQS circuit breakerがOpenの場合は、失敗数、VPCE/SQS状態、hard deadline、Prod p95を確認し、30秒のcooldown後に低流量でHalf-Open試行する。3回連続成功でClosed、失敗で再度Openとし、Prod p95悪化時は再試行しない。
- SQS circuit breakerがOpenの場合は、失敗数、VPCE/SQS状態、hard deadline、Prod p95を確認し、30秒のcooldown後に低流量でHalf-Open試行する。3回連続成功でClosed、失敗で再度Openとし、Prod p95悪化時は再試行しない。
- 個人情報漏えい疑いではSQS登録とUAT転送を両方止め、既存queue/DLQを削除せず保全する。
- ESM停止のquiesce条件は、要求後60秒以内に`Disabled`、Lambda② `ConcurrentExecutions=0`、in-flight=0を確認すること。確認できない場合はUAT ALB拒否/token revokeを適用し、visibility timeout中のメッセージを再送せず保全する。

## 削除

1. mirroring停止、queue/DLQの保全と必要な証跡取得。
2. `Project=api-mirroring-lab`タグでECS、ALB、RDS、DynamoDB、VPCE、Peering、API Gateway、Lambda、SQS/DLQ、AppConfig、Secrets/KMS、SNS、Scheduler、Route 53、CloudWatch Logs/EMF、metrics、alarms、Dashboard、ECR、S3、Private Health Check Source、EIPを棚卸しする。
3. ECR images、CloudWatch logs、S3 artifacts、RDS snapshot、証明書、監査ログの保持期限と所有者を決める。RDS final/manual snapshotは削除または保持を承認記録する。
4. Scheduler/EventBridge、Route 53 records/PHZ、Health Check、Private API custom domain/association、VPCE、Peeringを依存順に削除する。Health Check Sourceと関連Health Checkを削除した後、`AWSServiceRoleForRoute53PrivateHealthChecks`の削除可否を承認し、Private CAを使用した場合はCA、証明書、OCSP設定も削除/保持確認する。
5. ECS/ALB/RDS/DynamoDB、Lambda/API Gateway、SQS/DLQ、AppConfig、Secrets/KMS、SNS、ECR、S3、CloudWatch Logs/EMF、alarms、Dashboardを削除し、Private Health Check Source、EIP、各ARNが`Describe`で残っていないことを確認する。CloudWatch Metrics自体は個別削除できないため新規EMF出力を停止し、15か月の失効を記録する。RDSの`backup_retention_period`、`DeleteAutomatedBackups`、final/manual snapshotの保持または削除を明示的に記録し、t4g系のCPU credit課金も確認する。
6. Cost Explorer/Budgetsで翌日・7日後の残存課金を確認し、削除実施者、確認者、時刻、保持したリソースを記録する。
