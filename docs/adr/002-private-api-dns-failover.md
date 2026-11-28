# ADR-002 Private API Gateway、Private DNS、Failover

## 決定案（Phase 0承認候補）

Private REST API + execute-api Interface VPC Endpoint + Private Custom Domain + Route 53 Private Hosted Zoneを採用する。`api.example.internal`のPrimaryを中継、Secondaryを本番Internal ALBとし、同じSAN証明書と本番Bearer契約を使う。

## 背景/制約

独自ドメインは購入しない。Route 53はDNS切替であり、HTTPを中継しない。公開ACM DNS検証はprivate domainで使えないため、ラボ証明書のACM importまたはPrivate CAが必要。

## トレードオフ

Private Endpoint/Custom Domainの関連付けは反映に時間がかかる。Private Hosted ZoneのFailoverはDNS cache、既存TCP、クライアントretryに左右される。自動切替は`EndpointType=PRIVATE`のPrivate Endpoint Health Check（Health Check Sourceを含む）を採用候補とし、CloudWatch Alarmは通知・手動切替判断に限定する。実装・同一アカウント/リージョン・3 AZ Source・RTO実測の承認後に採用を確定する。
