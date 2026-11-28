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
| Path/bodyの同一user IDは同一semantic field IDで決定的変換する | [マスキング](../design/masking-idempotency.md) | SQS仕様、DB設計、ADR-004 | TC-013 | 確認済み。実装後に未実施 |
| POST/PUT/DELETEの成功Prod ETagがsequenceとなり、DDB ENQUEUED/COMPLETEを確認してから進み、順序不明時はUAT enqueueを停止する | [Service B API契約](../api/service-b-contract.md)、[順序・冪等性](../design/masking-idempotency.md) | SQS仕様、DB設計、Retry設計、Runbook | TC-007、TC-008 | 確認済み。競合/timeout実装試験は未実施 |
| Main FIFOは`MessageGroupId=resourceKey`、通常dedup IDはHMAC済みIdempotency-Key | [SQSメッセージ仕様](../design/sqs-message.md) | Masking、Retry、IAM、Runbook | TC-007、TC-008 | 確認済み。AWS設定/CDK Assertionは未実施 |
| Failure stateはMirrorFailureRecordsを正本とし`pending -> sent -> sourceAckReady`。sourceAckReadyはSQS削除完了を意味しない | [SQSメッセージ仕様](../design/sqs-message.md) | Masking、Retry、基本設計、Runbook、IAM | TC-010、TC-011、TC-029 | 確認済み。クラッシュ位置別の実装試験は未実施 |
| Failure FIFOもresourceKeyで順序付け、後続がある/不明なGroupは自動再送しない | [SQSメッセージ仕様](../design/sqs-message.md)、[Runbook](../operations/runbooks.md) | Retry、受入テスト、IAM operator権限 | TC-007、TC-029 | 確認済み。運用試験は未実施 |
| Lambda① 7秒/lease 15秒、Lambda② 30秒/processing lease 35秒/visibility 180秒 | [Timeout/Retry設計](../design/retry-observability.md)、[順序・冪等性](../design/masking-idempotency.md) | API、基本設計、Runbook | TC-004、TC-007、TC-009 | 確認済み。実測未実施 |
| Cost lab profileは各ECS service 1 taskを1 AZへ置き、ALB subnetだけ2 AZ。HAではない | [Cost estimate](../cost/estimate.md)、[ADR-008](../adr/008-lab-cost-profile.md) | Network、Phase計画、要求事項 | TC-022 | 確認済み。ALB cross-zoneおよびAZ障害はAWS環境で未試験 |
| Lambda③/Schedulerは60秒以内の検知を保証しない。CloudWatch metric health checkは同じprobe control pathを共有し、health-checker/AZ障害時の自動failoverを保証しない | [Network/DNS/TLS](../design/network-dns-tls.md) | ADR-002、要件矛盾表、Runbook、Retry、TC scope | TC-002、TC-026 | 文書照合済み。AWS実測未実施 |
| Health-checker障害時のDNS fallbackは承認workflowのみ。Alias pairをProd ALBのSimple Aliasへ一括置換/復元し、roleを対象recordへ限定する | [IAM](../design/iam-security.md)、[Runbook](../operations/runbooks.md) | Network/DNS/TLS、ADR-002、CI/CD、受入台帳 | TC-034、TC-035 | 文書照合済み。IAM/Route 53実動作は未実施 |
| Lambda1/2/3・Scheduler IAM、Service A role、SG egress、VPCE種類が一致し、Prod/UAT間に経路を作らない | [IAM](../design/iam-security.md)、[Network](../design/network-dns-tls.md) | 基本設計、コスト内訳、TC scope | TC-015、TC-016、TC-034 | 文書照合済み。CDK/Reachability Analyzerは未実施 |
| HMAC/group/idempotency keyはproject epoch中固定。in-place rotationをしない | [Masking/冪等性](../design/masking-idempotency.md) | IAM、ADR-004、Test Strategy、TC-008 | TC-008、TC-013 | 確認済み。運用・鍵更新手順の実地試験は未実施 |
| Labは3 ECS task、16 endpoint-AZ、RDSは各20GB、ALB基本費とLCUを分離し未価格化項目を別掲 | [Cost estimate](../cost/estimate.md) | ADR-008、Phase計画、レビュー記録 | TC-022 | 数式照合済み。Tokyo Price List/Calculatorの取得は未実施 |

## 最終レビュー手順

1. この表の全行を最新の作業差分に対して再確認する。
2. `rg`で古い値・状態名・secret名・endpoint数・価格仮定を検索し、差分を残さない。
3. Architect、Security/機密情報、SRE、Cost、Code、QAの独立レビューへ、同一commit SHAの完全な差分とこの表を渡す。全員のレビュー中は差分を変更しない。各役は担当文書だけでなく、共有する状態遷移・設定値・IAM/SG・Runbook・受入テストを横断確認する。
4. 各指摘を「現行差分の再現可能な問題」「既修正/履歴の再掲」「根拠不足/誤検出」に分類し、根拠、発生条件、影響、修正案を確認してから採否を決める。採用した修正は対象の正本・派生文書・テスト・本表を一つの変更として更新する。
5. 修正ごとに新しいcommit SHAを作り、影響する役割はそのSHAを再レビューする。変更前SHAの承認を流用しない。レビュー記録には各役の対象SHAと範囲を記録する。
6. Critical/Highが0件であることを確認してからPRをmergeする。AWS/受入テスト未実施は成功扱いにしない。
