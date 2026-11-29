# Phase 0 設計整合性チェック表

この表は、同じ契約を複数文書に記載している箇所の差分をレビューするためのチェックリストである。Phase 0設計の静的照合記録であり、実装・AWS動作・受入テストの成功を意味しない。

## レビュー改善

前回までのレビューで後続ラウンドから新しいHigh/Criticalが出た原因は、レビュー役ごとの確認単位が文書・専門領域に分かれ、状態遷移や数値を複数文書横断で照合する正本がなく、指摘修正後に過去レビュー結果をそのまま再利用していたことにある。修正担当側も、一つの指摘の解消をその指摘周辺だけで確認し、関連するIAM、図、Runbook、テスト台帳、コスト前提まで同じ契約へ更新できていなかった。

今回からこの表を設計不変条件の台帳として先に更新し、正本と全派生文書、受入テストをリンクする。各条件に変更があった場合は、その条件を見たレビュー承認を失効扱いにする。最終レビューは同一の作業ツリー差分・同一HEAD・この表を全役へ渡して、レビュー中の文書更新を止める。修正が出た場合は差分を再固定し、影響する全役に再レビューを依頼する。レビュー結果はCritical/High/Medium/Lowと根拠付きで記録し、文書上の静的照合とAWS実測を区別する。

| 不変条件 | 正本 | 照合する文書 | 受入テスト | 今回の静的照合 |
|---|---|---|---|---|
| Service Aは固定後に変更せず、通常のAPI契約だけを使う | [Service B API契約](../api/service-b-contract.md)、[freeze manifest](../testing/service-a-freeze.template.json) | 基本設計、移行手順、Phase計画 | TC-024、TC-026、TC-027 | 確認済み。実装後に未実施 |
| Prod同期応答が最優先。mask/AppConfig/SQS/UATの失敗はProd応答を壊さない | [APIプロキシ](../design/api-proxy.md) | 基本設計、masking、受入テスト | TC-003、TC-014 | 確認済み。実装後に未実施 |
| 認証成功した変更だけを、許可されたpolicyでマスクして登録する | [APIプロキシ](../design/api-proxy.md)、[マスキング](../design/masking-idempotency.md) | IAM、SQS仕様、障害時シーケンス | TC-013〜016、TC-027 | 確認済み。実装後に未実施 |
| Path/bodyの同一user IDはroute policyによらず同一semantic field IDで決定的変換し、全opaque出力は128bit以上 | [マスキング](../design/masking-idempotency.md)、[ADR-004](../adr/004-deterministic-masking.md) | SQS仕様、DB設計、IAM | TC-013 | レビュー待ち。実装後に未実施 |
| POST/PUT/DELETEの成功Prod ETagがsequenceとなり、DDB ENQUEUED/COMPLETEを確認してから進み、順序不明時はUAT enqueueを停止する | [Service B API契約](../api/service-b-contract.md)、[順序・冪等性](../design/masking-idempotency.md) | SQS仕様、DB設計、Retry設計、Runbook | TC-007、TC-008 | 確認済み。競合/timeout実装試験は未実施 |
| Main FIFOのgroup識別子は`resourceKey`のみで、`MessageGroupId`とDDB partition key `groupId`へ同値を使う。本文に`groupId`属性は持たず、他の契約fieldは本文に含む。通常dedup IDはHMAC済みIdempotency-Key | [SQSメッセージ仕様](../design/sqs-message.md) | Masking、Retry、IAM、Runbook | TC-007、TC-008 | レビュー待ち。AWS設定/CDK Assertionは未実施 |
| Failure stateはMirrorFailureRecordsを正本とし`pending -> sent -> sourceAckReady`。sourceAckReadyはSQS削除完了を意味しない | [SQSメッセージ仕様](../design/sqs-message.md) | Masking、Retry、基本設計、Runbook、IAM | TC-010、TC-011、TC-029 | 確認済み。クラッシュ位置別の実装試験は未実施 |
| Failure FIFOもresourceKeyで順序付け、後続がある/不明なGroupは自動再送しない | [SQSメッセージ仕様](../design/sqs-message.md)、[Runbook](../operations/runbooks.md) | Retry、受入テスト、IAM operator権限 | TC-007、TC-029 | 確認済み。運用試験は未実施 |
| UAT成功後・source ACK前にsequenceがCOMPLETEなら`RESOLVED_NO_REPLAY`で監査解決し、UATを再呼出ししない | [SQSメッセージ仕様](../design/sqs-message.md)、[Runbook](../operations/runbooks.md) | retry、DLQ guard、IAM、受入台帳 | TC-029 | レビュー待ち。クラッシュ実装試験未実施 |
| Queue drain ETAはarrivalとの差分rateで算出し、純減なしは無限大。Main/DLQ/failure rateを分離する | [Retry/Observability](../design/retry-observability.md) | Alarm設計、Runbook、受入記録 | TC-017、TC-020 | レビュー待ち。metric計算/Alarm試験未実施 |
| Stale lease検索は`GSI1PK=lease#00..15`, `GSI1SK=leaseUntilEpochMs`の16 shard query後にbase row強整合確認を行う | [Masking/冪等性](../design/masking-idempotency.md) | IAM、retry/observability、Runbook | TC-007、TC-029 | レビュー待ち。DynamoDB Query/CDK試験未実施 |
| Lambda③はhealth probe専用（timeout20秒/ReservedConcurrency2/max event age60秒/scheduledTime age150秒超をmetricなしで破棄、DynamoDB route-control stateで実時刻300秒の自動failback hold-down）。Lambda⑤はDLQ guard/lease sweep（timeout90秒/ReservedConcurrency4/DLQ ESM MaximumConcurrency2/visibility540秒以上）。Lambda⑤はDynamoDB global lockで直列化する | [Retry/Observability](../design/retry-observability.md)、[Network/DNS/TLS](../design/network-dns-tls.md) | IAM、basic design、Runbook、受入台帳 | TC-026、TC-034 | 文書照合待ち。AWS concurrency/throttle/lock試験未実施 |
| Public Prod OpenAPIのUserIdValueはUUIDv4のみ。UAT opaque ID/phoneは未参照internal extensionと有効lease条件で分離し、必須header invalid時の400と403/defaultを記述する | [OpenAPI](../api/service-b-v1.openapi.yaml)、[API契約](../api/service-b-contract.md) | Service B、API contract tests | TC-025 | レビュー待ち。契約試験未実施 |
| Lambda① 7秒/lease 15秒、Lambda② 30秒/processing lease 35秒/visibility 180秒。Main maxReceiveCount=5は初回込み、Lambda② HTTP max attempts=4とは別 | [Timeout/Retry設計](../design/retry-observability.md)、[順序・冪等性](../design/masking-idempotency.md)、[SQS](../design/sqs-message.md) | API、基本設計、Runbook | TC-007、TC-009 | 確認済み。実測未実施 |
| Cost lab profileは各ECS service 1 taskを1 AZへ置き、ALB subnetだけ2 AZ。HAではない | [Cost estimate](../cost/estimate.md)、[ADR-008](../adr/008-lab-cost-profile.md) | Network、Phase計画、要求事項 | TC-022 | 確認済み。ALB cross-zoneおよびAZ障害はAWS環境で未試験 |
| Lambda③/Schedulerは60秒以内の検知を保証しない。CloudWatch metric health checkは同じprobe control pathを共有し、health-checker/AZ障害時の自動failoverを保証しない。failover RTOは保護されたuser GET成功まで。5分hold-downは自動failbackにだけ適用する。`/readyz`はauth gateを検査せず、401/403は別alarm | [Network/DNS/TLS](../design/network-dns-tls.md)、[Retry/Observability](../design/retry-observability.md) | ADR-002、requirements、Runbook、TC scope | TC-002、TC-026、TC-027 | 文書照合待ち。AWS実測未実施 |
| route-control stateは`lastProbeAt`を保持。Lambda①/②はgate OPEN、state不正/欠落、read失敗、150秒超staleでmirrorをfail-closed。Lambda②はESM Disabledを確認し未完了messageをACKしない | [Retry/Observability](../design/retry-observability.md)、[API proxy](../design/api-proxy.md) | IAM、requirements、basic design、TC-026/034、Runbook | TC-026、TC-034 | 今回追加。独立再レビュー待ち。AWS stale/failover実測未実施 |
| gate OPEN/stale期間の全Prod mutation（direct/Relay）をlast fresh probe以降で照合。未転送または不明ならUAT mirrorを停止し、sequence skip/automatic replayなし。Gate closeは未転送なしの証明または別途承認済み修復後に二者承認 | [Masking/冪等性](../design/masking-idempotency.md)、[Runbook](../operations/runbooks.md) | basic design、migration、requirements、TC-026 | TC-026 | 今回追加。独立再レビュー待ち。実地復旧未実施 |
| Health-checker障害時のDNS fallbackは承認workflowのみ。Alias pairをProd ALBのSimple Aliasへ一括置換/復元し、roleを対象recordへ限定する | [IAM](../design/iam-security.md)、[Runbook](../operations/runbooks.md) | Network/DNS/TLS、ADR-002、CI/CD、受入台帳 | TC-034、TC-035 | 文書照合済み。IAM/Route 53実動作は未実施 |
| Lambda④ manual replayerはUAT lease-signing key、UAT/API、対象台帳だけに到達し、main/DLQ/failure queueとESMを操作しない | [IAM](../design/iam-security.md)、[SQS](../design/sqs-message.md) | 基本設計図、Runbook、cost、TC-015/029 | TC-015、TC-029 | 文書照合待ち。IAM/CDK試験未実施 |
| Lambda③ IAMは対象Logs、health-checker OnFailure Standard queue、Route 53 state rowのみ。Lambda⑤ IAMはDLQ source/業務failure FIFO/health-checker Standard queue、限定DDB/ESM/Logs。Scheduler delivery roleとLambda実行Roleのdestination権限を分離 | [IAM](../design/iam-security.md) | Network、Runbook、CDK Assertions | TC-015、TC-034 | 文書照合待ち。Policy Simulator/CDK未実施 |
| Lambda①〜⑤/Scheduler IAM、Service A role、SG egress、VPCE種類が一致し、Prod/UAT間に経路を作らない | [IAM](../design/iam-security.md)、[Network](../design/network-dns-tls.md) | 基本設計、コスト内訳、TC scope | TC-015、TC-016、TC-034 | レビュー待ち。CDK/Reachability Analyzerは未実施 |
| HMAC/group/idempotency keyはproject epoch中固定。in-place rotationをしない | [Masking/冪等性](../design/masking-idempotency.md) | IAM、ADR-004、Test Strategy、TC-008 | TC-008、TC-013 | 確認済み。運用・鍵更新手順の実地試験は未実施 |
| Labは3 ECS task、16 endpoint-AZ、RDS各20GB、ALB basic fixed chargeとLCU allowanceを分離。PrivateLink processingとDNS Firewall standard query/domain-listを既知項目へ加算し、NAT standard data transfer/Firewall logs等は未価格化。ユーザー提示¥55,500〜58,200と明細ベース既知項目¥54,415〜57,525（20%予備費込み）の差は未解消 | [Cost estimate](../cost/estimate.md)、[ADR-008](../adr/008-lab-cost-profile.md) | Phase計画、レビュー記録、TC-022 | TC-022 | 今回更新。Tokyo Price List/Calculator未実施 |
| Main queue maxReceiveCount=5/visibility180秒、DLQ visibility540秒以上。Lambda⑤ timeout90秒に対してAWSの6倍推奨を適用し、SQS ESM MaximumConcurrency最小値2を使う | [Retry/Observability](../design/retry-observability.md)、[SQS](../design/sqs-message.md) | Network、IAM、受入台帳 | TC-009、TC-034 | 修正済み。AWS上のCDK/ESM検証は未実施 |
| Schedulerは60秒配信精度、Lambda async queue ageは最大60秒。context scheduled timeをpayloadへ渡し、age150秒超をstale dropする。Lambda maximum retry attempts=0でもthrottle/system retryはevent ageまで続くためOnFailure queue、AsyncEventAge/AsyncEventsDroppedを監視 | [Network/DNS/TLS](../design/network-dns-tls.md)、[Retry/Observability](../design/retry-observability.md) | IAM、alarm、Runbook、TC-034 | TC-034 | 文書照合待ち。AWS async destination/throttle実測未実施 |
| Prod Bearer rotationはcurrent/previous verifierの短いoverlap、Service A task置換、Relay/direct確認、旧digest失効を定義し、緊急失効時は旧token rollbackを禁止する | [IAM](../design/iam-security.md)、[Runbook](../operations/runbooks.md) | requirements、TC-015/027 | TC-015、TC-027 | 修正済み。実credential rotation試験は未実施 |
| GitHub deploy roleはaud/subに加えimmutable repository_id/owner_id、ref、job_workflow_refをStringEqualsで限定し、実際のOIDC subject形式を実装前に確認する | [IAM](../design/iam-security.md) | deploy design、CI/CD、TC-015/035 | TC-015、TC-035 | 修正済み。GitHub/AWS trust token検証は未実施 |
| PII phone tokenはHMAC-SHA-256先頭128bitのBase32 26文字+`m_`で計28文字とし、Prod phone契約を変えずUAT有効leaseに限ってopaque stringとして受け付ける | [Masking](../design/masking-idempotency.md)、[Service B contract](../api/service-b-contract.md)、[OpenAPI](../api/service-b-v1.openapi.yaml) | DB/API契約、TC-013/025 | TC-013、TC-025 | 修正済み。masking実装/contract test未実施 |
| Traceabilityは全33要件とTC-001〜036を個別対応し、各TCの要件集合が本表・台帳・記録で一致する | [Traceability](../requirements/traceability.md)、[Acceptance](../testing/acceptance-tests.md)、[Records](../testing/test-case-records.md) | Test Strategy、CI | 全TC | 今回更新。静的照合後に結果を記録。実行テスト未実施 |
| DNS Firewallは3 VPCのstandard allowlist/default block、必要CNAME chain、restricted 7-day blocked-query logs、低cardinality block metricを使い、広いAWS suffixを許可しない。Firewall fail-closedが名前解決可用性へ与えるtrade-offを記録する | [Network/DNS/TLS](../design/network-dns-tls.md) | requirements、Cost、Test Strategy、Runbook、IAM | TC-036 | 今回追加。独立Security/Cost再レビュー待ち。AWS rule/metric runtime未試験 |
## 最終レビュー手順

1. この表の全行を最新の作業差分に対して再確認する。
2. `rg`で古い値・状態名・secret名・endpoint数・価格仮定を検索し、差分を残さない。
3. Architect、Security/機密情報、SRE、Cost、Code、QAの独立レビューへ、同一commit SHAの完全な差分とこの表を渡す。全員のレビュー中は差分を変更しない。各役は担当文書だけでなく、共有する状態遷移・設定値・IAM/SG・Runbook・受入テストを横断確認する。
4. 各指摘を「現行差分の再現可能な問題」「既修正/履歴の再掲」「根拠不足/誤検出」に分類し、根拠、発生条件、影響、修正案を確認してから採否を決める。採用した修正は対象の正本・派生文書・テスト・本表を一つの変更として更新する。
5. 修正ごとに新しいcommit SHAを作り、影響する役割はそのSHAを再レビューする。変更前SHAの承認を流用しない。レビュー記録には各役の対象SHAと範囲を記録する。
6. Critical/Highが0件であることを確認してからPRをmergeする。AWS/受入テスト未実施は成功扱いにしない。
