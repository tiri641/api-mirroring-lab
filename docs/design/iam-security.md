# IAM・セキュリティ設計

## 1. Secret分離

| Secret | 参照主体 | 用途 |
|---|---|---|
| `prod/service-a/client-token` | Service Aのserver-only実行Role | 256-bit以上のランダムなclient Bearer。ブラウザ・Next.js client bundle・Lambda①・Prod ECSへ露出しない |
| `prod/service-b/client-token-verifiers` | Lambda①、Prod ECS task | client BearerのSHA-256 verifier。高エントロピーtokenをconstant-time比較し、実Bearerを保存しない |
| `prod/service-b/relay-assertion-key` | Lambda①、Prod ECS task | 60秒有効の内部経路署名。直接接続とRelay接続のログ分類用で、API認証に使わない |
| `prod/service-b/idempotency-hash-key` | Prod ECS task | canonical request hashをHMACし、低エントロピーPIIを含み得るhashの辞書照合を防ぐ |
| `uat/service-b/relay-token` | Lambda② | UAT relay専用Bearer。Service A/Prod/UAT ECSから読めない |
| `uat/service-b/relay-token-digest` | UAT ECS task | UAT relay BearerのSHA-256 verifier。実Bearerを保存しない |
| `uat/service-b/idempotency-hash-key` | UAT ECS task | UATのcanonical request hashを環境固有HMACで保護 |
| `uat/service-b/lease-signing-key` | Lambda②、Lambda④、UAT ECS task | 短期のGroup leaseを署名し、期限切れ・古いfence tokenのUAT副作用を拒否 |
| `mirroring/hmac/key` | Lambda① | 決定的マスキング。project epoch中は固定 |
| `mirroring/idempotency/key` | Lambda① | Idempotency-Keyのopaque化。UAT record/再送期間中は固定。Lambda②はSQS中のopaque keyを変更せず転送 |
| `mirroring/group/key` | Lambda① | MessageGroupId生成。resourceが存在するproject epoch中は固定。Lambda②はSQSのGroup IDをそのまま扱う |
| `prod/db/credentials` | Prod ECS task | Prod RDS |
| `uat/db/credentials` | UAT ECS task | UAT RDS |
| lab CA private key | CI/管理者のみ | 証明書発行。実行Lambdaは参照不可 |

Secrets Manager ARNは環境/用途単位で固定し、Lambdaの平文環境変数へ秘密を置かない。Service A ECS task Roleだけが実際のProd client Bearerを読み、Lambda①は受信したBearerをSHA-256 verifierとconstant-time比較し、成功時に元のAuthorization headerをProdへそのまま転送する。Prod Service Bも同じactive/previous verifier集合で認証を再検証するため、直接FailoverとRelayで認証契約は同じである。SHA-256 digestは256-bit以上のランダムtokenから作る検証専用値で、Bearerとして使えない。UATは独立した実BearerをLambda②だけが持ち、UAT ECSは別のdigest verifierで検証する。Prod/UATのtokenとverifierを共有しない。HMAC/group/idempotency keyを稼働中に差し替えると既存ID・Group・冪等性照合が変わる。Phase 0 labではin-place rotationを禁止し、更新は全queue/record解決とUAT DB resetを伴う新project epochだけで行う。データを保持したままのrotationにはstable mapping/re-key設計が必要で、今回の対象外とする。


## 1.1 Prod Bearer rotationと緊急失効

`prod/service-a/client-token`はECS task起動時に取得するcurrent Bearer、`prod/service-b/client-token-verifiers`はLambda①とProd ECSが読むcurrent/previousのtoken verifier集合とする。routine rotationは、(1) 新Bearerを発行し新旧digestを短いoverlap期間だけ検証可能にする、(2) Service Aのsecret versionを新値にしてECS serviceをforce new deploymentし全taskが新値を読む、(3) Relay経由とFailover directの保護APIで新tokenの成功を確認、(4) 旧digestをverifier集合から削除し全validatorの反映を確認、の順とする。実行中taskのsecret自動refreshは前提にせず、task置換とvalidatorの反映確認を記録する。

漏えい時は該当digestを直ちに無効化し、旧tokenへのrollbackを禁止する。新tokenをService Aへ設定してtaskを置換し、Relay/direct双方で認証を確認するまで一時的な401をCriticalとして扱う。Lambda①とProd ECSのvalidatorが同じ許可集合へ収束したことを確認し、旧secret version・CloudTrail変更ID・実施者/確認者を記録する。UAT tokenとProd tokenは別系統である。

## 2. Role権限

| Role | 許可 | 明示的に禁止/不要 |
|---|---|---|
| Service A ECS task execution role | ECR pull、CloudWatch Logsへ出力。ECR/Logsは各Common Endpointとtask definitionのARNだけに限定 | Service A application task role、DB/業務Secret、SQS、UAT ALB |
| Service A ECS application task role | `prod/service-a/client-token` read。Public lab CA trust bundleはイメージ内に固定 | ECR pull、CloudWatch Logs、Prod verifier、UAT Secret、RDS、SQS、UAT ALB |
| Lambda① | Prod ALB HTTPS、main queueだけのSQS SendMessage、対象AppConfig Data Plane、Prod client-token-verifiers/relay-assertion-key・HMAC/idempotency/group key read、MirrorCircuitStateのGLOBAL/ROUTE53と有限route keyのGet/条件付きPut/Update、MirrorGroupBlocksのresourceKey HMAC rowのGet/条件付きPut/Update、MirrorFailureRecordsのmasked envelope Put、CloudWatch Logs | client Bearer secret、SQS receive/delete、failure queue send、UAT token/verifier、Route53 change、DB access、DynamoDB Scan/Delete |
| Lambda② UAT forwarder | main queueのReceive/Delete/ChangeMessageVisibility/GetQueueAttributes、failure queueだけのSendMessage、UAT ALB HTTPS、UAT token・lease-signing-key read、対象AppConfig Data Plane、MirrorCircuitStateのROUTE53 gateとGLOBAL/CONTROLのStrong Get、MirrorGroupBlocks/MirrorFailureRecordsの条件付きGet/Put/Update、CloudWatch Logs、自己のMain ESM ARN限定の`lambda:GetEventSourceMapping`/`lambda:UpdateEventSourceMapping` | Prod ALB、Prod token/HMAC、Route53 change、GLOBAL/CONTROL更新、DynamoDB Scan、任意queue送信/削除、任意Lambda/ESM操作 |
| Lambda④ manual replayer | failureRecordId/attemptIdで特定したMirrorFailureRecordsのmasked envelope読取、`manualReplayAttemptsConsumed < 3`を含むfailureRecordId/sequence/READY/lease条件付きUpdate、対象Group/sequenceのGetと有効なrecoveryIdの検証、対象sequenceの条件付きUpdate、UAT ALB HTTPS、UAT token・lease-signing-key read、対象AppConfig Data Plane read（`uatForwardingEnabled`）、MirrorCircuitStateのROUTE53/PRIMARY_RECOVERYとGLOBAL/CONTROL Strong Get、CloudWatch Logs | main/DLQ/failure queueのReceive/Send/Delete、Event Source Mapping操作、Prod ALB/Secret、Route53、DynamoDB state更新/任意行更新/Scan |
| Lambda③ Health probe | CloudWatch Logsの対象Log Groupへの`CreateLogStream`/`PutLogEvents`、health-checker failure Standard queueへの`sqs:SendMessage`（Lambda非同期OnFailure destination）、`MirrorCircuitState`の`PK=ROUTE53`/`GLOBAL`に限定した`GetItem`/条件付き`PutItem`/`UpdateItem`、Main ESM ARN限定の`lambda:GetEventSourceMapping`/`lambda:UpdateEventSourceMapping` | Secrets Manager、業務SQS、他のDynamoDB partition、他のESM、Route 53変更、DB access。API Gateway/ALB/Logs/DynamoDB/Lambda endpointへのnetwork経路は[IAMではなくNetwork設計](network-dns-tls.md)で限定する |
| Lambda⑤ DLQ guard/watchdog | DLQ sourceだけの`ReceiveMessage`/`DeleteMessage`/`ChangeMessageVisibility`/`GetQueueAttributes`、業務failure FIFOとhealth-checker failure Standard queueだけの`SendMessage`、対象DynamoDB table/GSIの`GetItem`/条件付き`PutItem`/`UpdateItem`/限定`Query`、allowlist済みESM ARNだけの`GetEventSourceMapping`/`UpdateEventSourceMapping`、対象Log GroupへのLogs書込み | main queueの受信/削除/送信、その他queue/table/GSI/ESM、Secrets Manager、Prod/UAT ALB、Route 53変更、DynamoDB `Scan`。SQS/Lambda/Logs/DynamoDBへのネットワーク経路は[IAMではなくNetwork設計](network-dns-tls.md)で限定する |
| Lambda⑥ Payload Guard | 対象Log GroupだけのCloudWatch Logs書込み。API Gateway authorizerのInvokeはLambda resource policyでREST API ARN、SourceArn、SourceAccountを限定。VPC接続後のsteady-state execution roleにEC2 ENI permissionsなし | Secrets Manager、Prod/UAT ALB、SQS、DynamoDB、AppConfig、internet/任意public egress、request event/header値のログ、他APIからのInvoke |
| EventBridge Scheduler target Role | `lambda:InvokeFunction`をLambda③ probeとLambda⑤ lease sweepのqualifier付きARNへ、Scheduler delivery failure時の`sqs:SendMessage`をhealth-checker Standard queue ARNへ | allowlist外Lambda/queue invoke、Route53変更、アプリSecret読取。Lambda functionの非同期OnFailure destination送信は各Lambda実行Roleに別途許可 |
| ECS Prod task execution role | Prod ECR pull、CloudWatch Logs。Secretのtask-definition injectionは使わない | application task role、DB/業務Secret、他環境Secret、SQS、Route53 |
| ECS Prod application task role | Prod DB Secret、Prod client-token-verifiers、relay-assertion-key、idempotency-hash-key、Prod RDS | ECR pull、Logs権限、Service A client Bearer、UAT Secret、SQS、Route53 |
| ECS UAT task execution role | UAT ECR pull、CloudWatch Logs。Secretのtask-definition injectionは使わない | application task role、DB/業務Secret、他環境Secret、SQS、Route53 |
| ECS UAT application task role | UAT DB Secret、UAT relay-token-digest、UAT lease-signing-key、UAT RDS | ECR pull、Logs権限、UAT relay Bearer、Prod Secret、SQS write |
| GitHub UAT | ECR push、CDK deploy UAT、Lambda/ECS UAT update | Prod Role、Route53 production change |
| GitHub Prod | Environment承認後のECR promote/CDK prod update | branch/fork外、任意iam/passrole |
| GitHub DNS break-glass | `dns-override` protected Environment承認後、Hosted Zone ARN限定の`route53:ChangeResourceRecordSets`（正規化名`api.example.internal`、type `A`、action `CREATE/UPSERT/DELETE`のみ）、同Zoneのrecord list/read、変更ID read。DNS overrideより先にroute-control rowをOPENへ条件更新する限定`dynamodb:UpdateItem` | Health Check更新、PHZ/VPC association変更、他record変更、任意AWS resource、route-control gateをCLOSEDにする操作、指定reusable workflow外のAssumeRole |
| DLQ operator | 保護された再送workflowの実行Roleとしてのみ発行。health-checker failure queue/業務failure queueのReceive/GetQueueAttributes/Delete、DLQ read、Lambda④ replay aliasへの`lambda:InvokeFunction`、MirrorFailureRecords/MirrorGroupBlocksの対象keyへのGetItem/QueryとmanualReplayState/releaseAuditId付き条件付きUpdateItem。共通のGroup release前、かつInvokeまたはCOMPLETE解決前に`manualReplayRoundsConsumed < 3`の条件付きatomic counter incrementと`recoveryId`・`actor/changeId`記録、Main ESM ARN限定の`lambda:GetEventSourceMapping`/`lambda:UpdateEventSourceMapping`、Main queue ARN限定の`sqs:GetQueueAttributes`、`cloudwatch:GetMetricStatistics`（metric単位でIAM resourceを指定できないためResource=*。集計読取のみ）、監査付きrecoveryId所有者変更 | main queueへのSendMessage/Delete、DynamoDB Scan、全文ログ公開、任意の別Lambda/queue操作、監査記録なしのGroup解除 |
| PII emergency operator | `MirrorCircuitState(PK=GLOBAL, SK=CONTROL)`の`piiEmergencyStop`/`uatForwardingPaused`をchangeId/actor/time付き条件更新、対象main queue policyの`sqs:SetQueueAttributes`、指定UAT ingress SG/ESMへの緊急停止、CloudTrail/Alarm確認 | 任意DynamoDB行、任意queue policy/SG/ESM、main queue送信/削除、Secret閲覧、CloudTrail evidenceなしのlatch解除 |
| GitHub mirror-gap-close | `mirror-gap-close` protected Environmentで2者承認・照合証跡がある場合だけ、`MirrorCircuitState`のROUTE53 route-control rowとGLOBAL/CONTROL pause latchを同一Runbook手順で条件更新。workflowは現在OPEN、`failoverEpoch`一致、Prod DB mutation集合の全件照合、未解決数0または承認済み修復済みを検査し、監査changeId/actor/timeを記録 | Route 53変更、queue/ESM操作、他のDynamoDB partition/attribute、対象外workflowからのAssumeRole、照合証跡なしのgate/latch解除 |

再送workflowは保護されたmainの検証済みコードからだけ実行し、承認必須のGitHub Environmentと専用OIDC Roleに結び付ける。Environmentのデプロイブランチをmainに制限し、AWS Roleを直接引き受ける権限を人間のoperatorに付与しない。operatorは対象failureRecordIdと変更承認・UAT照合証跡のIDを登録する。workflowは任意コマンドや任意DynamoDB式を受け取らず、固定された条件付き更新だけを実行する。再送workflowだけが手動復旧用のDynamoDB更新・replay alias Invoke・failure source削除・Main ESM更新権限を持つ。IAM自体ではConditionExpressionの使用を強制できないため、workflow・Role・Environmentの変更をレビュー必須とする。緊急停止のqueue policy変更は別の承認済み緊急停止権限に属する。

### 手動再送Roleの信頼条件

再送Role の trust policy は GitHub OIDC provider を principal、`sts:AssumeRoleWithWebIdentity` を action に指定する。以下をすべて `StringEquals` で要求し、キー欠落・値不一致を拒否する。再利用workflowの資格情報取得jobで `dlq-replay` Environment と承認を適用し、保護されたmainのコードを実行する。入力に実行するref・スクリプト・AWS API式を含めない。

| IAM trust condition key | 必須値 |
|---|---|
| `token.actions.githubusercontent.com:aud` | `sts.amazonaws.com` |
| `token.actions.githubusercontent.com:sub` | このリポジトリの `dlq-replay` Environment に対する完全なsubject。Phase 7の設定時にGitHubの発行形式（不変のリポジトリIDを含む場合はその形式）を確認し、ワイルドカードなしで固定 |
| `token.actions.githubusercontent.com:ref` | `refs/heads/main` |
| `token.actions.githubusercontent.com:repository_id` と `token.actions.githubusercontent.com:repository_owner_id` | Phase 7で確認した対象リポジトリと所有者の不変ID |
| `token.actions.githubusercontent.com:job_workflow_ref` | `tiri641/api-mirroring-lab/.github/workflows/dlq-replay.yml@refs/heads/main` |

同じEnvironmentを使う別workflow、branch、forkからは引受不可。設定後に正規workflowの引受成功と、別workflowの引受拒否を検証する。[AWS IAMのGitHub OIDC条件キー](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_iam-condition-keys.html#condition-keys-wif)、[GitHubの再利用workflowとOIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows)。

ESM操作、キュー属性、Lambda実行の集計読取については、各サービスのIAM Actionに対するresource指定可否を確認する。[LambdaのIAMリファレンス](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html)、[SQSのIAMリファレンス](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-api-permissions-reference.html)、[CloudWatchのIAMリファレンス](https://docs.aws.amazon.com/service-authorization/latest/reference/list_cloudwatch.html)。

Lambda⑥をVPCへattach/updateするAWS側前提として、実行Roleへ`ec2:CreateNetworkInterface`、`DescribeNetworkInterfaces`、`DescribeSubnets`、`DeleteNetworkInterface`、`AssignPrivateIpAddresses`、`UnassignPrivateIpAddresses`が必要で、AWSはResource `*`を指定している。これを常設しない。VPC attachment ENI permissionsはAPI Gatewayからのauthorizer invokeとDNS切替を有効化する前の制限付きprovisioning段階だけ付与し、attach完了後のCDK follow-upで除去する。`steady-state EC2 network-interface permissionsなし`をCDK synth/IAM readbackで確認後にだけauthorizerを有効化する。除去できない・workflowが中断した場合はauthorizer routeを無効のままにし、permission cleanupを完了する。VPC config自体を後日変更する場合も同じ段階を再実行する。[AWS Lambda VPC permissions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc.html)に基づく。

DNS break-glass roleのOIDC trustは`aud=sts.amazonaws.com`、対象repository/ownerのimmutable ID condition、Environment `sub`、`ref=refs/heads/main`、および`job_workflow_ref=tiri641/api-mirroring-lab/.github/workflows/dns-override-reusable.yml@refs/heads/main`をすべて`StringEquals`で要求する。Environment `sub`とrepository IDは実token値を取得して設定し、例示のrepository名だけのsubjectをそのまま使用しない。GitHub Environmentはmain branch限定・二者承認とし、呼出しworkflowとreusable workflowはCODEOWNERS保護する。AWSはGitHub OIDCの`job_workflow_ref`、`repository_id`、`repository_owner_id`、`ref` condition keyをサポートするが、AWS trust policyでは未対応の任意claimを条件にしない。Repository作成時期や設定により`sub`にowner/repository IDが含まれる場合があるため、実装前に対象repositoryのOIDC claim形式を確認し、trust policyと一致させる。Route 53のIAM条件でHosted Zone、正規化record name、record type、change actionを限定する。これらは複数値condition keyなので`ForAllValues:StringEquals`を使い、要求に含まれるすべての変更が許可値であることを評価する。IAMはAliasTarget値までは制約できないため、workflowは利用者入力のDNS名/targetを受け取らず、CDK outputsで固定したProd ALBのDNS名とHostedZoneIdだけを使う。CloudTrailへ変更者、approval、change batch digest、Route 53 change IDを記録する。

Route 53のrecord-name/type/action condition keyと正規化規則は[Route 53のIAM condition keys](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/specifying-conditions-route53.html)、reusable workflow条件の`job_workflow_ref`は[AWS STS condition keys](https://docs.aws.amazon.com/service-authorization/latest/reference/list_sts.html)および[GitHub reusable workflow OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows)を参照する。

Lambda①は`MirrorCircuitState(PK=GLOBAL, SK=CONTROL)`の`piiEmergencyStop`と`uatForwardingPaused`を対象リクエストごとに強整合readし、cacheを使わない。PII latchがOPEN、UAT pauseがtrue、read失敗またはdeadline超過ならSQS登録をfail-closedにするが、本番転送・応答は続ける。Lambda②とLambda④もUAT HTTP送信直前に両flagを強整合readし、OPEN/true/欠落/不正/read failureならUAT I/Oを行わない。Lambda②は自己のMain ESMをDisabledにし、元messageはACKしない。Lambda④はreplayを拒否し監査する。Lambda③は`MirrorCircuitState(PK=ROUTE53, SK=PRIMARY_RECOVERY)`で5分安定復旧hold-down、`failoverGapGate`、`lastProbeAt`を管理する。Primary probe異常時は (1) route-control gateをOPENにする、(2)失敗した場合は独立したGLOBAL/CONTROL `uatForwardingPaused=true`更新を試みる、(3)Main ESMをDisabledにして状態を確認する、(4)UAT制御状態のいずれかを確認後にRoute 53用Primary unhealthy metricを発行する。全state更新とESM停止が失敗した複合制御障害でもProd可用性を優先してDNS failover signalは発行し、Critical `FailoverControlUncertain`を通知する。この最後のケースではUAT処理が続く可能性を排除できず、gateを自動解除せず、Prod DB mutation台帳による全件照合を必須とする。Lambda①/②は`lastProbeAt`が150秒より古い場合もfail-closedとする。Lambda③は各有効probe完了時に`lastProbeAt`を更新する。PII漏えい検出はpayloadを送らずlatchを条件付きでOPENにする。緊急停止ではoperatorがmain queue policyでLambda①の`SendMessage`を明示Denyし、UAT ALB ingressを拒否し、ESMを止める。これらはDynamoDB状態と独立した二次遮断であり、同時・瞬時の原子切替とは扱わない。

`mirror-gap-close` Roleは他のdeploy/break-glass Roleと分離する。OIDC trustは`aud=sts.amazonaws.com`、実tokenから取得した完全一致の`sub`、immutable `repository_id`/`repository_owner_id`、`ref=refs/heads/main`、固定した`job_workflow_ref`を`StringEquals`で要求する。`sub`はprotected Environmentを含む実claimと照合し、値を確認するまではtrust policyをdeployしない。workflowは`mirror-gap-close` Environmentの二者承認、main branch限定、固定reusable workflowとCODEOWNERS保護を必須とし、wildcard claim、PR/forkからのAssumeRole、他workflowからの直接invokeを許可しない。workflowはProd DBの対象期間mutation集合と各Correlation IDのsequence/SQS/UAT outcomeまたは承認済み修復記録を照合し、未解決0件・証跡digest・failoverEpoch一致を満たさない限りroute-control gateまたはGLOBAL pauseを解除しない。

DynamoDBのテーブルARN制限はテーブル単位のアクセス制御である。`MirrorCircuitState`の固定PK `GLOBAL`、`ROUTE53`、`DLQ_GUARD`に加え、Lambda①のroute circuit breakerは有限route key `route#POST#/users`、`route#PUT#/users/:id`、`route#DELETE#/users/:id`だけを使い、これらを`dynamodb:LeadingKeys`の明示許可値に列挙する。未知routeから任意keyを生成しない。`MirrorGroupBlocks`の動的`groupId=resourceKey`はHMAC値であり、IAMの固定LeadingKeysでは制限できないため、専用table ARN・必要なGet/Put/Update actionだけを許可し、`Scan/Delete`を禁止する。アプリは有限route allowlist、HMAC生成、key構築、条件付き更新、入力検証で動的Group/sequence/failure rowを制限する。`MirrorFailureRecords`も同様に対象table ARNと必要actionだけを許可し、`Scan`を禁止する。Lambda⑤のstale lease検出は`GSI1PK=lease#<00..15>`の16 shardと`GSI1SK=leaseUntilEpochMs`への限定Queryで候補を得て、base tableの強整合Get後に条件付き更新する。

IAM policyはResourceをARNで限定する。AWS AppConfig Service Authorization Reference上、Data Planeの`StartConfigurationSession`と`GetLatestConfiguration`はいずれも対象のconfiguration ARN（`arn:...:application/.../environment/.../configuration/...`）へ限定できるため、そのResourceを使用する。`NextPollConfigurationToken`はIAM権限ではなくクライアント側の状態であり、Lambdaのメモリへ保存する。実装時はIAM Policy Simulator/CDK Assertionsで両actionのResource評価を確認し、`Resource:"*"`へのフォールバックは設けない。VPCE endpoint policyも対象AppConfig/SQS/Secrets/Lambda ARNと実行Roleへ限定する。`iam:PassRole`の対象Roleを明示し、IAM Access Analyzer/Policy SimulatorとCDK AssertionsをCIへ追加する。

## 3. API/SSRF防御

転送先は固定設定のみ。絶対URL、host header、proxy header、redirect、IPv4/IPv6 literal、link-local metadata、localhost、RDS/Secretsのポートへの接続を拒否する。HTTP clientはredirect followをOFFにし、connect/read/overall timeoutを設定する。

## 4. ログとデータ保護

CloudWatch LogsはCloudWatch Logsの標準サービス管理暗号化、SQS/DLQは`SSE-SQS`、RDS/Secrets ManagerはAWS管理KMS key、ECRはサービス標準AES-256暗号化を使い、Customer managed KMS keyおよびSQS `SSE-KMS`は採用しない。独自key ARNや`kms:*`権限を実行Roleへ付与しない。CloudWatch custom metricsはEMFでLogsへ出力し、NATなしのCommon VPCでもLogs Interface Endpointだけで成立させる。暗号化方式をCMK/SSE-KMSへ変更する場合はkey/API費用、key policy、IAM、endpoint policy、CDK Assertionsを再レビューする。SQS queue policy/VPCE policyはqueue ARNとRole ARNを限定する。ALB access logはraw request URLを保存するため、Phase 0ラボのInternal ALBではaccess loggingを無効化し、Service BのPIIサニタイズ済みJSONログとALB CloudWatch metricsだけを使う。実運用でALB access logを有効化する場合は、Failover用ALBを分離して同様にURIを保存しない設定を承認する。Service A Next.js server/API logもallowlist方式とし、routeTemplate、method、status、duration、correlationIdだけを記録する。request URL/path/query、headers、Authorization、body/response、例外message/stackは記録しない。API Gateway Access Logは固定allowlistの`requestId`、`status`、`latency`、`integrationStatus`だけを出力する。業務APIのExecution LogはOFF、Data tracingも常にOFFとし、URL query、path parameter、Authorization、body、integration responseをCloudWatchへ出力しない。Log Groupは7日以下の検証保持、最小IAM、削除確認を設定する。

## 5. GitHub OIDC

UAT/Productionのdeploy roleは別々にし、OIDC trustは`aud=sts.amazonaws.com`、対象repoのimmutable `repository_id`と`repository_owner_id`、Environmentを含む`sub`、許可branchの`ref`、固定Reusable Workflowの`job_workflow_ref`をすべて`StringEquals`で検証する。GitHubのrepository名やEnvironment名だけに依存しない。AWS IAMはGitHubの`repository_id`、`repository_owner_id`、`ref`、`job_workflow_ref` claimをcondition keyとして扱える。

```json
{
  "Condition": {
    "StringEquals": {
      "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
      "token.actions.githubusercontent.com:sub": "<実際のOIDC tokenで確認したEnvironment subject>",
      "token.actions.githubusercontent.com:repository_id": "<immutable repository ID>",
      "token.actions.githubusercontent.com:repository_owner_id": "<immutable owner ID>",
      "token.actions.githubusercontent.com:ref": "refs/heads/main",
      "token.actions.githubusercontent.com:job_workflow_ref": "tiri641/api-mirroring-lab/.github/workflows/deploy-uat.yml@refs/heads/main"
    }
  }
}
```

この例は信頼条件の設計ひな型で、未設定の数値やsubjectを含むためそのままdeployできない。Productionは同じ条件で専用のEnvironment subject、Production reusable workflow、承認済みEnvironmentを使う。実装前にGitHubが当該repositoryへ発行する実tokenの`sub`形式（immutable owner/repo IDを含むか）、各ID、`ref`、`job_workflow_ref`を承認済み手順で確認して固定する。subjectはEnvironment利用時の実形式に完全一致させる。wildcard subject、mutable repo nameだけの許可、branch/environmentを省いた信頼は不可。

UAT/Production Environmentにはprotected branch、reviewer、別concurrency groupを設定する。fork/PR/未許可branchはAssumeRole不可。workflowは`id-token: write`を明示し、それ以外は最小権限、第三者Actionは完全SHA固定とする。対象stack/ECR ARN・image digest・CloudFormation service roleを制限し、`iam:PassRole`は`iam:PassedToService`別StatementでECS task、Lambda、CloudFormationの受け手を固定する。ProductionはEnvironment承認後、UATで検証した不変digestだけを昇格する。信頼ポリシー変更はCode OwnerレビューとCloudTrail監査を必須にする。

AWS IAM GitHub claim condition key: [IAM condition context keys](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_iam-condition-keys.html)。GitHub claimとimmutable subject: [GitHub OIDC reference](https://docs.github.com/en/actions/reference/security/oidc)。Reusable workflow trust: [GitHub OIDC reusable workflows](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows)。

## 6. AppConfig・Fault Injectionの境界

AppConfig writer Roleは実行Roleから分離し、configuration profile、environment、JSON Schema、許可されたversionだけを書き込める。Lambda①/②はAppConfig Data PlaneをAWS IAM認証付きTLSで取得し、有限のroute/masking policy IDだけを検証する。取得・schema・version・期限検証の失敗時は常にfail-closedでUAT登録/転送を停止し、last-known-goodを実行に使わない。独自artifact署名検証は要件に含めない。変更は承認・CloudTrail・version固定とセットで扱う。

Fault Injectionは本番とは別の専用検証AWSアカウントでのみ許可する。同一アカウントの`Environment=lab` Roleは採用しない。対象リソースARNをallowlist化し、検証アカウントのIAM policy、Organizations SCP/Deny、期限付きsession tag、承認チケット、CloudTrail監査を組み合わせる。ProductionアカウントにはFault Injection、RDS停止、ECS停止、Secret変更を全Fault Injection主体に対して明示的にDenyする。非認証・期限切れ・対象外ARNの起動を拒否する。今回のPrivate Hosted Zone FailoverはCloudWatch metric health check方式のため、Private Endpoint Health Check Source用service-linked roleと`iam:CreateServiceLinkedRole`権限は作成しない。

## 7. Lambda④ replay・KMS前提

Lambda④はInvocationごとにAppConfig Data Planeから最新設定を取得し、`uatForwardingEnabled=true`を検証する。cache/LKGは使用しない。加えて`MirrorCircuitState(PK=ROUTE53, SK=PRIMARY_RECOVERY)`を強整合readし、`failoverGapGate=CLOSED`かつ`lastProbeAt`が150秒以内、`MirrorCircuitState(PK=GLOBAL, SK=CONTROL)`の`piiEmergencyStop=false`かつ`uatForwardingPaused=false`を確認する。いずれかが欠落・不正・stale・取得不能ならUAT HTTPを実行しない。Roleは対象AppConfig configuration read、MirrorFailureRecords/MirrorGroupBlocksの対象record条件付きGet/Update、route/global stateのGetだけを持ち、state更新、SQS操作、ESM操作を持たない。failure recordは`manualReplayAttemptsConsumed < 3`、record ID/sequence/READY状態、lease不在を条件として送信前に予約し、Group roundはoperatorだけが`manualReplayRoundsConsumed < 3`を条件に予約する。Lambda④は一致するrecoveryIdを検証し、Group解除・round加算は担当しない。予約後の実行失敗で枠を戻さない。Lambda①のroute circuit breakerは有限route keyだけを使い、`dynamodb:LeadingKeys`へ許可値を明示する。動的HMAC `resourceKey`のMirrorGroupBlocksは専用table ARNとGet/Put/Updateだけに限定し、固定LeadingKeysを偽装せずScan/Deleteを拒否する。

暗号化方式のコスト基準はCloudWatch Logs service-managed encryption、SQS/DLQ `SSE-SQS`、RDS/Secrets Manager AWS-managed KMS key、ECR AES-256 defaultとする。Customer managed KMS keyとSQS `SSE-KMS`は採用しない。将来変更する場合はkey月額料金/API料金をコスト見積へ追加し、Key policy、IAM、endpoint policy、CDK Assertionsを再レビューする。
