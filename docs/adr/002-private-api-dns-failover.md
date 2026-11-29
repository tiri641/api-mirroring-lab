# ADR-002 Private API Gateway、Private DNS、Failover

## 決定案（Phase 0承認候補）

Private REST API + execute-api Interface VPC Endpoint + Private Custom Domain + Route 53 Private Hosted Zoneを採用する。`api.example.internal`のPrimaryを中継、Secondaryを本番Internal ALBとし、同じSAN証明書と本番Bearer契約を使う。2AZ labではLambda③の個別TLS probeが出すCloudWatch標準メトリクスをRoute 53 CloudWatch metric health checkへ結び、両レコードの自動Failover判定に使う。

## 背景/制約

独自ドメインは購入しない。Route 53はDNS切替であり、HTTPを中継しない。公開ACM DNS検証はprivate domainで使えないため、ラボ証明書のACM importまたはPrivate CAが必要。

## トレードオフ

Private Endpoint Health CheckはVPC内のHealth Check Sourceを3 AZに配置する要件があり、Private Endpoint Health CheckをCloudWatch metric health checkとcalculated health checkで併用できない。したがってsingle-compute-AZ labでは、1分SchedulerのLambda③からPrimary (`/readyz`) とSecondary (`/health`) を個別にTLS検証して標準resolutionのsuccess/failure metricを発行し、Route 53 CloudWatch metric health checkを両failover recordへ関連付ける。Secondaryではこのhealth checkとALB `EvaluateTargetHealth=true`の両方を必要とする。Route 53 CloudWatch metric health checkは同じAWS accountのstandard-resolution metric、許可されたstatistic、1/1 alarmに限定され、M-of-Nやmetric mathを使えない。Route 53はAlarm stateでなくmetric data streamを監視する。Lambda③は1分scheduleなのでRTO 1分は保証されず、DNS cache、既存TCP、client retryも復旧時間に影響する。RTOはAWS障害試験で実測し、達成値を主張するのは観測結果が揃った後とする。

Route 53のHTTPS endpoint health checkerは証明書の有効性/hostnameを検証しないため、Lambda③のprobeはlab CA trust storeで実際のclient TLS検証を行う。CloudWatch metricが欠測した場合はUnhealthyとする。Prodが停止している場合はPrimary `/readyz`とSecondary `/health`がともに失敗し、DNS切替だけでは復旧しない。Primary `/readyz`は認証不要でRelayからProd `/health`までを検証するため、自動failoverの対象はRelay/API統合障害である。Bearer validator不整合は別metric/alarmで検知し、TC-027でRelay/direct双方のvalid/invalid tokenを確認する。

Route 53はPrimary health checkがHealthyへ戻るとPrimaryを再選択するため、failback hold-downをLambda③側に設ける。Scheduler payloadは`<aws.scheduler.scheduled-time>`を`scheduledTime`として渡す。`MirrorCircuitState(PK=ROUTE53, SK=PRIMARY_RECOVERY)`へ強整合読取・条件付き更新で連続成功開始時刻、実際のprobe成功時刻、最後のScheduler event時刻を保持し、scheduled timeと実際のprobe時刻の両方で300秒以上の連続成功後だけPrimary metricをHealthyへ戻す。probe失敗、scheduled-time gap 90秒超、実際のprobe gap 150秒超、DynamoDB制御状態の読取/更新失敗時はhold-downを破棄しUnhealthyを維持する。古い/重複eventは安定期間に加算しない。Primary復旧後のRoute 53 failbackはmetric回復に従って自動となる。5分hold-downは復旧flap抑制であり、Secondaryへのfailover RTOには含めず、実測記録は別にする。

UATの順序安全策として、Lambda③はPrimary probe不健全時にroute-control gateを先にOPENにし、Lambda①/②はgate OPENまたは`lastProbeAt`が150秒より古い場合にミラーを停止する。health-checkerの突然停止時はDNSのfailoverとstale freshness判定が同時刻になる保証がなく、最後に確定したprobeから150秒以内は既存のqueue処理が進む可能性がある。直接経路で成功したProd mutationは当然SQSを通らない。この構成はUATへの厳密なゼロ欠損/即時pauseを保証しないが、ProdのETag/versionとUAT sequence検証により順序の飛び越しを拒否し、差分をCorrelation IDで特定してUATを停止する。復旧後もgateは自動解除せず、全Prod mutationを照合し、未転送変更があれば別途承認済みのUAT修復を行う。自動再同期は対象外で、修復不能時はUAT mirrorを停止したままとする。

Primary/Secondary metricは同一Lambda③から発行する。Lambda③またはCommon VPC/VPCE/Logs経路が停止すると両metricが欠測し、Secondaryが選択されることを保証できない。このlab profileのTC-002ではhealth-check control pathを維持したRelay service-level failureだけをRTO測定対象とし、認証確認は保護されたuser GETで行う。health-checker自体の障害はTC-034でalarm・DNS挙動・operator actionを記録する。AZ全停止時にも自動切替が必要なら、独立した3AZ Private Endpoint Health Check Sourceなど別方式を選び、現在のCloudWatch metric方式との非併用制約を含む設計・費用承認を先に行う。

health-checker control path障害でDNS回答が不適切な場合の運用fallbackは、二者承認付き`dns-override` workflowだけにする。workflowはFailover Alias pairをProd ALBへのSimple Aliasへ一括置換し、復旧後にIaC定義のpairを復元する。IAMはHosted Zone、`api.example.internal`、A record、CREATE/UPSERT/DELETEに制限するが、AliasTarget値はIAMで制限できないため、workflowは固定CDK output以外を受け付けない。これは手動承認を伴う限定運用で、自動failoverやRTO保証の代替ではない。
