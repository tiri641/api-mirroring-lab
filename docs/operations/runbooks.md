# 運用Runbook一覧（Phase 0）

## デプロイ

1. PR Gate（lint/type/unit/integration/contract/CDK synth/Docker/audit）を確認。
2. ECRへcommit SHA imageをpush。
3. UAT EnvironmentでCDK/ECS/Lambdaを更新。
4. Health/contract/E2E smokeを実行。
5. Production Environment承認後、ECS rolling更新とLambda Alias 10%を開始。
6. 5分CloudWatch観測。失敗ならAliasを旧Versionへ、ECSはCircuit Breaker/旧task definitionへ戻す。
7. 成功なら100%へ切替え、Version/画像SHA/結果を記録。

## Prod Bearer rotation/緊急失効

- routine rotationでは、validator Secretへ新旧digestを一時的に登録してからService AのBearer Secretを更新し、Service A ECS serviceをforce new deploymentする。起動済みtaskが自動refreshすると仮定しない。
- 全Service A taskが新しいSecret versionを使うことを確認後、Relay経由とDNS direct failover先の両方で認証付き非破壊user GETを行う。body、ID、tokenは証跡へ保存しない。
- 新tokenの両経路が正常であることを確認して旧digestをvalidatorから削除する。Lambda①とProd ECSのvalidatorが同じcurrent/previous集合へ収束したこと、CloudTrail、Secret version、task deploymentを記録する。
- 漏えい時は旧digestを直ちに無効化し、旧tokenへのrollbackをしない。新しいBearerを発行してService A taskを置換し、Relay/direct双方を確認するまで401をCriticalとして扱う。実施者と確認者の二者で時刻・変更IDを記録する。

## フェイルオーバー

- `api.example.internal`のDNS回答、Primary/Secondary個別health、各CloudWatch metric health check/Alarm、ALB healthy host、API Gateway/Lambda errorsを確認する。Health checkはTLS client検証済みLambda③ probeのmetricを使い、metric欠測はUnhealthyとして記録する。
- health-checker failure queueが増加、またはLambda③ probe heartbeatが2分欠測した場合はFailover control path failureとしてCritical対応する。両health checkがUnhealthyになり得るためSecondaryへの自動切替を前提にせず、Scheduler/Lambda③/Logs VPCE/Route 53 metricを復旧し、認証付きdirect Prod probeで正常を確認する。DNS回答が不適切な場合は、`dns-override` protected GitHub Environmentの二者承認workflowを使う。workflowはDNS record変更より先に`failoverGapGate=OPEN`を監査付きで条件更新し、既存のPrimary/Secondary `api.example.internal A` Alias recordを単一のSimple Alias（Prod Internal ALB、`EvaluateTargetHealth=true`）へ一つのChangeBatchで置換する。利用者入力のtargetは受け付けず、Hosted Zone/record name/type/actionとCDK outputのProd ALB DNS名・HostedZoneIdと完全一致するtargetだけを許可し、callerが提示した値の不一致はRoute 53 APIを呼ぶ前に拒否する。Route 53の変更状態がINSYNCになり、新規TCPによるBearer付き非破壊APIが成功したことを確認し、変更期限・CloudTrail change ID・承認者を記録する。Health-check path復旧後はIaCに記録したFailover Primary/Secondaryの2 Alias recordを一つのChangeBatchで復元し、DNS回答・Health Check・認証疎通を確認する。失敗時は変更を重ねず、直前のIaC record setへ戻してCloudTrailとRoute 53 change statusを確認する。
- Primaryだけの障害ならSecondaryへ切替え、サービスAの新規TCPでBearer付き非破壊APIのprod応答を確認する。Service B側の認証結果も記録する。
- Secondaryも不健全ならDNS切替では復旧しない。本番サービス障害としてService B/ECS/RDSを調査。
- 既存TCP/Keep-Aliveは移送されない。RTO証跡に含める。
- RTO測定は同一Common VPCの固定テストクライアントとAmazonProvidedDNS Resolverを使い、障害注入時刻、Health Check unhealthy時刻、DNS回答変更時刻、各ResolverでのPrimary/Secondary回答、TCP接続時刻、Service Aと同じBearerと合成UUID v4 `X-Request-ID`で保護された`GET /users/{syntheticId}`のHTTP 200時刻をUTCで記録する。fixtureは事前作成した合成ユーザーIDに限定し、レスポンスbodyを破棄し、body/ID/tokenをログや証跡へ保存しない。障害注入時刻からSecondary経由の最初の認証付きHTTP 200までをRTOとする。新規TCPを1秒間隔で最大300秒試す。連続3回HTTP 200は別の安定確認時刻として記録し、RTOには含めない。既存Keep-Aliveは使用しない。公開`/health`は認証を要求しないため、認証互換性のRTO判定には使わない。

## フェイルバック

- Lambda③はDynamoDB route-control状態を使い、scheduled timeと実probe時刻の両方で連続成功が300秒に達した後だけ`RelayPrimaryProbe=1`を発行する。probe失敗、scheduled time gap 90秒超、実probe gap 150秒超、または状態読み書き障害でhold-downをリセットし、metricをUnhealthyに保つ。Route 53のPrimary選択はこのmetric回復後に自動で戻る。Lambda①/②は`lastProbeAt`が150秒より古い場合もmirrorをfail-closedにする。運用者はDNS回答、Health Check、CloudWatch metric/Alarm、API Gateway/Lambda/Prod ALBのhealth・5xx・latencyを確認する。照合の正本はProdのIdempotency記録であり、業務mutationと同一DB transactionで保存したCorrelation ID、ingressPath、opaque Idempotency-Key、resultVersionを使う。照合対象期間は最後のfresh probe以降とし、その間の全Prod mutationをSQS sequence/send記録およびUAT outcomeへCorrelation ID単位で突合する。CloudWatch logsは補助証跡であり、単独で完全性を証明しない。Prod mutation記録はgateがOPENの間削除せず、gate close後も90日保持する。未転送・不明・証跡欠損が一件でもあればUAT mirrorを停止したままSQS/DLQ/failureを保全し、sequence skipや自動再送をしない。別途承認済みUAT修復の完了または未転送変更0件の証明、照合digest、二者承認がそろう場合だけgateを閉じられる。gate closeの根拠が不完全なら自動close/再開を拒否する。
- hold-down中にSecondaryを維持する必要がある場合は、二者承認付き`dns-override` workflowで固定CDK outputのProd ALB Simple Aliasへ切り替え、解除時にIaCのFailover Alias pairへ戻す。任意targetを受け付けない。
- 自動failback後に新規TCPでRelay経路のTLS/Bearerと非破壊APIを確認する。ミラー再開は別手順として、queue age、DLQ、UAT health、AppConfig、順序台帳を確認してから行う。
- failback後は同一Correlation ID/requestIdの二重処理がないこと、Secondaryへの新規流入が止まりPrimaryへ戻ったこと、SQS送信差分とUAT結果を確認する。

## DNS Firewall blocked query

- `AWS/Route53Resolver`のblock metric/alarmで増加を検知したら、通常ログやチケットへdomain/QNAMEを転記せず、制限されたSecurity roleで7日保持のDNS Firewall query logだけを調査する。QNAMEは秘密を含む可能性があるため、調査証跡は集計値、rule group ID、時刻、変更IDを使う。
- 必要なAWS service endpointまたはPrivate Hosted Zone名がblockされた場合は、CNAME chainと実際のVPC/endpointを設計書・CDK outputから特定し、二者レビュー後に最小domain allowlistだけを更新する。広い`*.amazonaws.com`許可は追加しない。
- DNS Firewall障害時はfail-closedにより名前解決が止まり得る。Prod APIへの影響と許可済みDNS疎通を確認し、SecurityとSREの判断を記録する。fail-openへの切替はDNS exfiltration抑止を弱めるため、このRunbookだけで独断実施しない。

## DLQ/Failure Queue再送

1. 保護された再送workflowを申請し、`correlationId`、opaque `requestId`、`idempotencyKey`、`resourceKey`、failureTypeとUAT照合証跡のIDを承認者へ示す。手順3以降のAWS更新はこのworkflowの専用Roleが実行する。
2. 原因が除去され、現行schema/masking key epochと互換であることを確認する。
3. DLQ operator Roleで対象main ESMをDisabledにし、GetEventSourceMappingのDisabled確認からLambda②の最大実行時間30秒以上を待つ。対象Groupの処理lease、高並行実行や遅延がないことを台帳とCloudWatch ConcurrentExecutionsで照合する。Main queueのin-flight=0を補助条件として確認する。近似値の非ゼロ・取得不能は停止する。Lambda② executions=0と対象Groupの実行中処理なしを確かめられない場合は停止する。
4. `MirrorGroupBlocks`、対象failure record、UAT version/tombstoneを照合する。既に`COMPLETE`なら業務結果と版数を確認し、Lambda④を呼ばない。未完了なら対象が次の期待sequenceであることを確認し、不明またはUATの版数が新しい場合は停止する。既知の後続はmain ESMを止めたまま保持する。
5. 両分岐共通で、最新AppConfigの`uatForwardingEnabled=true`、ROUTE53 gate=CLOSEDかつ`lastProbeAt` 150秒以内、GLOBAL `piiEmergencyStop=false`/`uatForwardingPaused=false`を確認する。BLOCKEDの同一Groupに対し、`manualReplayRoundsConsumed < 3`を条件にround counterを原子的に+1予約する。operator actor/changeIdとrecoveryIdを同時に記録する。4回目はInvoke・Group解除・failure source削除・main ESM再開をすべて0回で終了し、証跡を保全してエスカレーションする。予約後crashでも枠を戻さない。結果不明または中断後は強整合readで同じrecoveryIdを照合する。一致した既存予約は再利用して再加算しない。別recoveryId・権限のない別所有者による上書きは拒否する。
6. `COMPLETE`は`RESOLVED_NO_REPLAY`へ監査付き条件更新する。未完了だけは有効な予約に紐づけてfailure recordを`READY`へ条件更新し、一意のattemptIdとfailureRecordIdを指定してLambda④ replay aliasを同期Invokeする。Lambda④は予約と各gateを再検証し、同じIdempotency-Keyで1件だけ処理する。masked envelope本文はCLIへ出さない。Lambda④はSQSやESMを操作しない。
7. 両分岐共通で、処理結果と版数、正しいrecoveryIdに対応する完了・監査記録、運用gateを照合する。同じ予約の所有者だけがGroup解除を条件付き確定する。解除確定と終端記録を照合してからfailure sourceを削除し、他にESM停止理由がないことを再確認して最後にmain ESMを再開する。途中の失敗・結果不明時は後続操作を止め、同じrecoveryIdの記録とSQS/ESMの実状態から処理済みの工程を照合する。再開できない場合は停止を維持し、CloudTrailと台帳に判断理由を残す。
8. 元の担当者が復帰できない場合は、交代承認と旧処理leaseの終了を先に確認する。DLQ operator Roleで同じrecoveryIdと現在の所有者を条件に、所有者だけを新担当へ変更し、旧/新actor・変更ID・UTCを監査記録する。同じrecoveryIdと消費済みcounterを維持し、旧所有者の続行を拒否する。未承認・条件不一致・書込み結果不明は続行せず、強整合readで照合する。

## ミラー停止・再開

- 通常のUATメンテナンス/過負荷はbuffer-onlyとする: 先にEvent Source Mappingをdisableし、`Disabled`を確認してin-flight処理を保全した後、`uatForwardingEnabled=false`を反映する。`sqsEnqueueEnabled=true`は維持する。queue age、保持期限80%/90%、drain ETAを監視し、14日で期限切れになる見込みなら停止継続を再承認する。
- 完全停止（mask不具合、PII疑い、本番性能劣化）: 先にEvent Source Mappingをdisableし、`Disabled`・in-flight保全を確認してからAppConfig `mirroringEnabled=false`、`sqsEnqueueEnabled=false`、`uatForwardingEnabled=false`を反映する。AppConfig取得/検証失敗時も新規SQS登録を停止し、Lambda②は送信せずACKしない。
- 緊急PII停止: Global `MirrorCircuitState(PK=GLOBAL, SK=CONTROL).piiEmergencyStop=true`をstrongly consistent readされる状態へ条件付き更新し、変更時刻/changeIdを記録する。同時にmain SQS queue policyでLambda① RoleのSendMessageを明示Denyする。次にUAT ALBのLambda② SGからの443 ingressを拒否し、ESMをdisable、`Disabled`とin-flight処理終了を確認する。AppConfig flagは最後にOFFにする。既に確立したHTTP接続や設定反映中の送信を完全中断できないため、停止時刻・CloudTrail・未完了request/queueを記録して保全する。queue policy、DDB latch、UAT ingressの実効状態を別々に確認し、SG/tokenの緊急措置は承認済みoperatorだけが行う。手動再送は承認RoleからLambda④だけをInvokeし、Lambda④はUAT HTTP直前にGlobal latchのpiiEmergencyStopとuatForwardingPausedを強整合readする。停止中またはread失敗ならreplayを拒否して監査し、operatorからUATへ直接送信しない。
- AppConfig invalid/ESM停止失敗: Lambda②はUAT I/Oを行わず、対象main ESM ARNのdisableを要求し、timeout 30秒内の最大20秒で`Disabling -> Disabled`を確認する。確認できない場合はbatch itemをfailedとして返しCritical通知する。Lambda③はESM操作を持たない。Lambda②失敗が5回に達してDLQへ移動した場合はLambda⑤ guardがmain ESMを停止してquiesceする。guard lock競合/失敗、停止未確認、in-flight処理終了未確認はDLQ itemをACKせず、可視化とoperatorのUAT ALB ingress拒否へ進む。CloudTrailと時刻を記録する。
- 予期しないLambda②失敗/DLQ検知: Lambda⑤ guardはbatch size 1、DLQ ESM MaximumConcurrency=2で起動する。DynamoDB `DLQ_GUARD/LOCK`を取得できない場合はmessageをACKせずvisibility timeout後に再試行する。guardは最初にmain ESMをdisableして新規受信を止める。`Disabled`確認後、既存Lambda②の最大30秒HTTP処理が終わるまでquiesceし、group leaseと`ConcurrentExecutions`を確認する。quiesceできない場合はDLQ itemをfailedとして保持し、UAT ALB拒否へ進む。強整合sequence rowが`ENQUEUED/PROCESSING`なら`BLOCKING -> BLOCKED_RECORDED`へ条件付き遷移する。既に`COMPLETE`ならUATを再呼出しせず完了versionを保持したままGroupをblockedにして隔離する。矛盾状態/状態取得失敗は成功扱いにしない。failure recordを保存し、failure queue送信と`failureDeliveryState=sourceAckReady`を確認してからDLQ ESMへ成功応答する。CloudTrailのESM更新/読取、DynamoDB更新、DLQ受信、failure queue送信を相関IDで記録する。`Disabled`、Lambda②処理終了、blocked状態、`sourceAckReady`の4点が揃わない場合はfailed itemとして保持し、ESM再開・DLQ redrive・manual replayを禁止する。guard timeoutは90秒、DLQ visibility timeoutは540秒以上。停止/処理終了を確認できない場合は承認済みoperatorがUAT ALB SG拒否を適用する。
- 再開: mask policy/Secret/queue age/DLQを確認 → `mirroringEnabled=true`、`sqsEnqueueEnabled=true`、`uatForwardingEnabled=true`を順に反映 → 伝播確認 → 最後にMapping enable → 低流量で確認。実効条件は全flagとAppConfigValidのANDであり、不一致ならOFFを有効とする。
- SQS circuit breakerがOpenの場合は、失敗数、VPCE/SQS状態、hard deadline、Prod p95を確認し、30秒のcooldown後に低流量でHalf-Open試行する。3回連続成功でClosed、失敗で再度Openとし、Prod p95悪化時は再試行しない。
- 個人情報漏えい疑いではSQS登録とUAT転送を両方止め、既存queue/DLQを削除せず保全する。
- ESM停止のquiesce条件は`Disabled`、Lambda② `ConcurrentExecutions=0`、in-flight=0を確認すること。ESM状態は1秒間隔・最大30秒で確認し、Lambda実行終了はCloudWatchとSQS属性で観測する。要求後60秒以内の完了は保証しない。確認できない場合はUAT ALB拒否/token revokeを適用し、visibility timeout中のメッセージを再送せず保全する。

## 削除

1. mirroring停止、queue/DLQの保全と必要な証跡取得。
2. `Project=api-mirroring-lab`タグでECS、ALB、RDS、DynamoDB、VPCE、Peering、API Gateway、Lambda、SQS/DLQ、AppConfig、Secrets/KMS、SNS、Scheduler、Route 53、CloudWatch Logs/EMF、metrics、alarms、Dashboard、ECR、S3、CloudWatch metric health check、EIPを棚卸しする。
3. 月1回8時間の検証後にDB状態を保持する必要がある場合は、承認済みの暗号化RDS snapshotを作成し、snapshot完了・識別子・保持期限を二者確認した後でDB instanceを削除する。次回はsnapshotからrestoreしてendpoint差分を検証する。計画既定では追加のfinal snapshotを作らず、retained automated backupsを残さない。保持要件による例外、削除フラグ、manual snapshotの保持期限を削除承認時に明記する。ECR images、CloudWatch logs、S3 artifacts、証明書、監査ログも保持期限と所有者を決める。
4. Scheduler/EventBridge、Route 53 records/PHZ、CloudWatch metric health check、Private API custom domain/association、VPCE、Peeringを依存順に削除する。Private Endpoint Health Checkを将来追加した場合はSource/Health Checkを先に削除し、`AWSServiceRoleForRoute53PrivateHealthChecks`のcleanup要否を確認する。Private CAを使用した場合はCA、証明書、OCSP設定も削除/保持確認する。
5. ECS/ALB/RDS/DynamoDB、Lambda/API Gateway、SQS/DLQ、AppConfig、Secrets/KMS、SNS、ECR、S3、CloudWatch Logs/EMF、alarms、Dashboardを削除し、Health Check、EIP、各ARNが`Describe`で残っていないことを確認する。CloudWatch metricは新規発行を止め、失効/請求状態を記録する。RDSの`backup_retention_period`、`DeleteAutomatedBackups`、final/manual snapshotの保持または削除を明示的に記録し、t4g系のCPU credit課金も確認する。
6. Cost Explorer/Budgetsで翌日・7日後の残存課金を確認し、削除実施者、確認者、時刻、保持したリソースを記録する。
