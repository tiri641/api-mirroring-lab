# 移行・切り戻し方針

## 移行手順（計画停止0分目標）

1. Service A、Service B Prod、PostgreSQLをローカル/検証環境へ構築。
2. Service A→Prodの直接API連携を確認。
3. direct baselineのp50/p95/p99/平均/エラー/throughputを取得。以後の証跡に`profile=lab-constrained`または`profile=ha-verification`を付ける。
4. Service Aの内容をcommit/hash/manifestで固定し、`apps/service-a/**`、`package.json`、lockfile、Dockerfile、runtime設定manifestを対象にfreeze commit SHAとSHA-256 manifestを`docs/testing/service-a-freeze.json`へ保存する。CIはPRの変更パスとmanifest差分を検知し、接続先/DNS設定の許可変更以外を失敗にする。
5. Common/Prod/UATのAWS設計をsynth/Assertionsで確認（deployは承認後）。
6. 中継基盤をmirroring OFFで検証。
7. DNS切替の前提条件は、Service A freeze artifactの記録に加え、body/header/path/full URLの上限とContent-Length/Chunked/header-normalizationのTC-037 PoC合格記録があること。失敗・未実施・結果不明ならDNSを変更しない。合格記録を承認者が確認した後に限り、Service Aの接続先DNSを`api.example.internal`へ切替える。Alias recordのTTLは任意に短縮できないため、実際のtarget TTL、Resolver cache、client retryを記録する。
8. Primary経由のProd応答、auth、TLS、性能を確認。
9. AppConfigをroute単位でON。
10. SQS、Lambda②、UAT DBのCRUD/順序/冪等性を確認。
11. 障害試験・failover/failback・コスト確認。

Failover pathが開始した時点でUAT mirrorは安全側へ停止する。Lambda③が検出した場合はPrimary unhealthy metricより先にgateをOPENにする。health-checker自体が停止している場合はLambda①/②が`lastProbeAt`の150秒超過を検出してenqueue/forwardを止める。手動`dns-override` workflowはDNS recordを変更する前にgateをOPENへ条件更新する。DNS failback後も自動再開せず、最後の成功probe以降のProd mutationを`ingressPath`、Correlation ID、sequence/SQS/UAT outcomeで照合する。照合完了までqueueとUATを保全し、未転送や不明な変更があれば別途承認済み修復を行う。自動データ再同期・欠番skipは対象外であり、修復が終わらなければUAT mirrorを停止したままとする。

## 切り戻し

1. UAT Event Source Mappingの停止を要求し、`Disabled`、Lambda② `ConcurrentExecutions=0`、in-flight=0を確認して処理を保全する。ESM状態は1秒間隔・最大30秒で確認する。要求後60秒以内のquiesceは保証せず、確認できなければUAT ALB拒否/token revokeを適用する。
2. AppConfig `sqsEnqueueEnabled=false`、`uatForwardingEnabled=false`を反映し、SQSのin-flight/visible/DLQを確認して未処理メッセージを保全。
3. Route 53 Primaryを無効化し、Secondary Prod ALBへ切替え、名前解決と新規TCPで確認。
4. Primary中継のLambda/API Gatewayを調査する。Service Aのコード変更は行わない。
5. DNS/証明書/認証契約を壊さない。TTLと既存keep-alive接続を記録する。
6. 復旧後、Lambda③がscheduled time/実測時刻の両方で300秒連続成功probeを確認するとRoute 53は自動failbackする。probe失敗、scheduled time gap 90秒超、実probe gap 150秒超、状態Store障害ではhold-downをリセットする。failover RTOとfailback安定化時間は別々に記録する。gateは自動解除しない。最後の成功probe以降のProd mutationを`ingressPath`、Correlation ID、sequence/SQS/UAT outcomeで照合し、未転送変更なし、または別途承認済みUAT修復の完了を二者確認した後だけgateを閉じる。main FIFOのsequence/queueを確認してESMを再開し、段階的にmirroringを戻す。照合が不完全、後続順序が不明、または修復未完了ならqueueを保全してmirrorを停止したままとする。Secondaryを維持する必要がある場合だけ、承認済み`dns-override` workflowを使う。

## GitHub Actions停止時

CloudFormation/CDKの変更状態、ECS deployment、Lambda Alias、ECR SHA、CloudWatch Alarmをread-onlyで確認する。状態不明のdeployを盲目的に再実行しない。旧ECS task definitionまたは旧Lambda Version/Aliasへ、承認済み手順で明示的に戻す。

## 設計上の注意

Service A freeze manifestのruntime設定例外は`SERVICE_B_BASE_URL`だけとし、その値は`allowedServiceBOrigins`に完全一致するHTTPS originに制限する。URLはscheme/host/portを正規化して照合し、userinfo、path、query、fragment、wildcard、suffix matchを拒否する。現在の許可originは`https://api.example.internal`のみであり、DNS FailoverによりRelay/Prod ALBへ解決する。CIは保護されたbase commitのmanifestと同じcommitのvalidatorを読み取り専用で取り出し、候補からは比較対象のファイルと値だけを読み取る。workflowとrequired checkは保護環境で管理し、候補のworkflowやスクリプトを信頼する処理では実行しない。validatorには`--trusted-manifest`でbaseのmanifest、`--value`で候補の値を渡す。baseに承認済みmanifestがない場合は失敗させ、初回固定だけは別の承認で保護ブランチに記録する。allowlist更新を伴う接続先変更は承認済みbaseに反映してから別PRで評価する。CIは未登録host/portやSecret ARN変更を拒否する。認証Secret ARNの変更は接続先例外に含めない。routine Bearer rotationは固定ARNのSecrets Manager version更新とService A task置換で行い、manifest外の変更として扱わない。

Route 53の切替はHTTPを移送しない。クライアントDNSキャッシュ、既存TCP、Service AのHTTP client retryにより観測されるRTOは変動するため、TC-002/026で実測し、目標未達なら要件承認を再取得する。
