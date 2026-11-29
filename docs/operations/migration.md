# 移行・切り戻し方針

## 移行手順（計画停止0分目標）

1. Service A、Service B Prod、PostgreSQLをローカル/検証環境へ構築。
2. Service A→Prodの直接API連携を確認。
3. direct baselineのp50/p95/p99/平均/エラー/throughputを取得。以後の証跡に`profile=lab-constrained`または`profile=ha-verification`を付ける。
4. Service Aの内容をcommit/hash/manifestで固定し、`apps/service-a/**`、`package.json`、lockfile、Dockerfile、runtime設定manifestを対象にfreeze commit SHAとSHA-256 manifestを`docs/testing/service-a-freeze.json`へ保存する。CIはPRの変更パスとmanifest差分を検知し、接続先/DNS設定の許可変更以外を失敗にする。
5. Common/Prod/UATのAWS設計をsynth/Assertionsで確認（deployは承認後）。
6. 中継基盤をmirroring OFFで検証。
7. Service Aの接続先DNSを`api.example.internal`へ切替える。Alias recordのTTLは任意に短縮できないため、実際のtarget TTL、Resolver cache、client retryを記録する。
8. Primary経由のProd応答、auth、TLS、性能を確認。
9. AppConfigをroute単位でON。
10. SQS、Lambda②、UAT DBのCRUD/順序/冪等性を確認。
11. 障害試験・failover/failback・コスト確認。

## 切り戻し

1. UAT Event Source Mappingの停止を要求し、`Disabled`、Lambda② `ConcurrentExecutions=0`、in-flight=0を確認して処理を保全する。ESM状態は1秒間隔・最大30秒で確認する。要求後60秒以内のquiesceは保証せず、確認できなければUAT ALB拒否/token revokeを適用する。
2. AppConfig `sqsEnqueueEnabled=false`、`uatForwardingEnabled=false`を反映し、SQSのin-flight/visible/DLQを確認して未処理メッセージを保全。
3. Route 53 Primaryを無効化し、Secondary Prod ALBへ切替え、名前解決と新規TCPで確認。
4. Primary中継のLambda/API Gatewayを調査する。Service Aのコード変更は行わない。
5. DNS/証明書/認証契約を壊さない。TTLと既存keep-alive接続を記録する。
6. 復旧後、Lambda③がscheduled time/実測時刻の両方で300秒連続成功probeを確認するとRoute 53は自動failbackする。probe失敗、scheduled time gap 90秒超、実probe gap 150秒超、状態Store障害ではhold-downをリセットする。failover RTOとfailback安定化時間は別々に記録し、ミラー欠損期間を確認してから段階的にmirroringを再開する。Secondaryを維持する必要がある場合だけ、承認済み`dns-override` workflowを使う。

## GitHub Actions停止時

CloudFormation/CDKの変更状態、ECS deployment、Lambda Alias、ECR SHA、CloudWatch Alarmをread-onlyで確認する。状態不明のdeployを盲目的に再実行しない。旧ECS task definitionまたは旧Lambda Version/Aliasへ、承認済み手順で明示的に戻す。

## 設計上の注意

Route 53の切替はHTTPを移送しない。クライアントDNSキャッシュ、既存TCP、Service AのHTTP client retryにより観測されるRTOは変動するため、TC-002/026で実測し、目標未達なら要件承認を再取得する。
