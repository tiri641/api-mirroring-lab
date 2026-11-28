# IAM・セキュリティ設計

## 1. Secret分離

| Secret | 参照主体 | 用途 |
|---|---|---|
| `prod/service-a/client-token` | Service Aのserver-only実行Role | 256-bit以上のランダムなclient Bearer。ブラウザ・Next.js client bundle・Lambda①・Prod ECSへ露出しない |
| `prod/service-b/client-token-digest` | Lambda①、Prod ECS task | client BearerのSHA-256 verifier。高エントロピーtokenをconstant-time比較し、実Bearerを保存しない |
| `prod/service-b/relay-assertion-key` | Lambda①、Prod ECS task | 60秒有効の内部経路署名。直接接続とRelay接続のログ分類用で、API認証に使わない |
| `prod/service-b/idempotency-hash-key` | Prod ECS task | canonical request hashをHMACし、低エントロピーPIIを含み得るhashの辞書照合を防ぐ |
| `uat/service-b/relay-token` | Lambda② | UAT relay専用Bearer。Service A/Prod/UAT ECSから読めない |
| `uat/service-b/relay-token-digest` | UAT ECS task | UAT relay BearerのSHA-256 verifier。実Bearerを保存しない |
| `uat/service-b/idempotency-hash-key` | UAT ECS task | UATのcanonical request hashを環境固有HMACで保護 |
| `uat/service-b/lease-signing-key` | Lambda②、UAT ECS task | 短期のGroup leaseを署名し、期限切れ・古いfence tokenのUAT副作用を拒否 |
| `mirroring/hmac/key` | Lambda① | 決定的マスキング。project epoch中は固定 |
| `mirroring/idempotency/key` | Lambda① | Idempotency-Keyのopaque化。UAT record/再送期間中は固定。Lambda②はSQS中のopaque keyを変更せず転送 |
| `mirroring/group/key` | Lambda① | MessageGroupId生成。resourceが存在するproject epoch中は固定。Lambda②はSQSのGroup IDをそのまま扱う |
| `prod/db/credentials` | Prod ECS task | Prod RDS |
| `uat/db/credentials` | UAT ECS task | UAT RDS |
| lab CA private key | CI/管理者のみ | 証明書発行。実行Lambdaは参照不可 |

Secrets Manager ARNは環境/用途単位で固定し、Lambdaの平文環境変数へ秘密を置かない。Service A ECS task Roleだけが実際のProd client Bearerを読み、Lambda①は受信したBearerをSHA-256 verifierとconstant-time比較し、成功時に元のAuthorization headerをProdへそのまま転送する。Prod Service Bも同じdigestで認証を再検証するため、直接FailoverとRelayで認証契約は同じである。SHA-256 digestは256-bit以上のランダムtokenから作る検証専用値で、Bearerとして使えない。UATは独立した実BearerをLambda②だけが持ち、UAT ECSは別のdigest verifierで検証する。Prod/UATのtokenとverifierを共有しない。HMAC/group/idempotency keyを稼働中に差し替えると既存ID・Group・冪等性照合が変わる。Phase 0 labではin-place rotationを禁止し、更新は全queue/record解決とUAT DB resetを伴う新project epochだけで行う。データを保持したままのrotationにはstable mapping/re-key設計が必要で、今回の対象外とする。

## 2. Role権限

| Role | 許可 | 明示的に禁止/不要 |
|---|---|---|
| Service A ECS task | ECR pull、Logs、`prod/service-a/client-token` read。Public lab CA trust bundleはイメージ内に固定 | Prod verifier、UAT Secret、RDS、SQS、UAT ALB |
| Lambda① | Prod ALB HTTPS、main queueだけのSQS SendMessage、対象AppConfig Data Plane、Prod client-token-digest/relay-assertion-key・HMAC/idempotency/group key read、MirrorGroupBlocksとMirrorCircuitStateのGet/条件付きPut/Update、MirrorFailureRecordsのmasked envelope Put、CloudWatch Logs | client Bearer secret、SQS receive/delete、failure queue send、UAT token/verifier、Route53 change、DB access |
| Lambda② UAT forwarder | main queueのReceive/Delete/ChangeMessageVisibility/GetQueueAttributes、failure queueだけのSendMessage、UAT ALB HTTPS、UAT token・lease-signing-key read、対象AppConfig Data Plane、MirrorGroupBlocks/MirrorFailureRecordsの条件付きGet/Put/Update、CloudWatch Logs、自己のESM ARN限定の`lambda:GetEventSourceMapping`/`lambda:UpdateEventSourceMapping` | Prod ALB、Prod token/HMAC、Route53 change、DynamoDB Scan、任意queue送信/削除、任意Lambda/ESM操作 |
| Lambda④ manual replayer | failureRecordId/attemptIdで特定したMirrorFailureRecordsのmasked envelope読取、対象Group/sequenceの条件付きGet/Update、UAT ALB HTTPS、UAT token・lease-signing-key read、CloudWatch Logs | main/DLQ/failure queueのReceive/Send/Delete、Event Source Mapping操作、Prod ALB/Secret、Route53、任意のDynamoDB Scan/任意行更新 |
| Lambda③ | Primary/Secondary probe、EMFを含むCloudWatch Logs、async execution failure destination用health-checker Standard queueへのSendMessage、main/DLQ queueのGetQueueAttributes、DLQのReceive/Delete/ChangeMessageVisibility、業務failure FIFO queueだけのSendMessage、MirrorGroupBlocks/MirrorFailureRecords/MirrorCircuitStateのguard対象Get/条件付きPut/Update、`GSI1`限定Query、allowlist済みmain/DLQ ESM ARNへの`lambda:GetEventSourceMapping`/停止用`lambda:UpdateEventSourceMapping` | Route53 record change、業務Secret read、DB write、main/health-checker queueの任意Delete、DynamoDB Scan、allowlist外のqueue/Lambda/ESM操作 |
| EventBridge Scheduler target Role | `lambda:InvokeFunction`をLambda③のqualifier付きARNへ、delivery failure時の`sqs:SendMessage`をhealth-checker Standard queue ARNへ | 任意Lambda/queue invoke、Route53変更、アプリSecret読取 |
| ECS Prod | ECR pull、Logs、Prod DB Secret、Prod client-token-digest、relay-assertion-key、idempotency-hash-key、Prod RDS | Service A client Bearer、UAT Secret、SQS、Route53 |
| ECS UAT | ECR pull、Logs、UAT DB Secret、UAT relay-token-digest、UAT lease-signing-key、UAT RDS | UAT relay Bearer、Prod Secret、SQS write |
| GitHub UAT | ECR push、CDK deploy UAT、Lambda/ECS UAT update | Prod Role、Route53 production change |
| GitHub Prod | Environment承認後のECR promote/CDK prod update | branch/fork外、任意iam/passrole |
| GitHub DNS break-glass | `dns-override` protected Environment承認後、Hosted Zone ARN限定の`route53:ChangeResourceRecordSets`（正規化名`api.example.internal`、type `A`、action `CREATE/UPSERT/DELETE`のみ）、同Zoneのrecord list/read、変更ID read | Health Check更新、PHZ/VPC association変更、他record変更、任意AWS resource、指定reusable workflow外のAssumeRole |
| DLQ operator | health-checker failure queue/業務failure queueのReceive/GetQueueAttributes/Delete、DLQ read、Lambda④ replay aliasへの`lambda:InvokeFunction`、MirrorFailureRecords/MirrorGroupBlocksの対象keyへのGetItem/QueryとmanualReplayState/releaseAuditId付き条件付きUpdateItem、Emergency Stop専用queue policy変更 | main queueへのSendMessage/Delete、DynamoDB Scan、全文ログ公開、任意の別Lambda/queue操作、監査記録なしのGroup解除 |

DNS break-glass roleのOIDC trustは`aud=sts.amazonaws.com`、`sub=repo:tiri641/api-mirroring-lab:environment:dns-override`、および`token.actions.githubusercontent.com:job_workflow_ref=tiri641/api-mirroring-lab/.github/workflows/dns-override-reusable.yml@refs/heads/main`を`StringEquals`で要求する。GitHub Environmentはmain branch限定・二者承認とし、呼出しworkflowとreusable workflowはCODEOWNERS保護する。AWSはGitHub OIDCの`job_workflow_ref` condition keyをサポートするが、AWS trust policyではGitHubの任意custom claimを使わない。Repository作成時期や設定により`sub`にowner/repository IDが含まれる場合があるため、実装前に対象repositoryのOIDC claim形式を確認し、trust policyと一致させる。Route 53のIAM条件でHosted Zone、正規化record name、record type、change actionを限定する。これらは複数値condition keyなので`ForAllValues:StringEquals`を使い、要求に含まれるすべての変更が許可値であることを評価する。IAMはAliasTarget値までは制約できないため、workflowは利用者入力のDNS名/targetを受け取らず、CDK outputsで固定したProd ALBのDNS名とHostedZoneIdだけを使う。CloudTrailへ変更者、approval、change batch digest、Route 53 change IDを記録する。

Route 53のrecord-name/type/action condition keyと正規化規則は[Route 53のIAM condition keys](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/specifying-conditions-route53.html)、reusable workflow条件の`job_workflow_ref`は[AWS STS condition keys](https://docs.aws.amazon.com/service-authorization/latest/reference/list_sts.html)および[GitHub reusable workflow OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows)を参照する。

Lambda①は`MirrorCircuitState(PK=GLOBAL, SK=CONTROL)`のPII emergency latchとenqueue状態を**対象リクエストごとに強整合読み取り**し、キャッシュを使わない。読み取り失敗またはdeadline超過時はSQS登録をfail-closedにするが、本番転送・応答は続ける。Prod/UAT Service Bはそれぞれの環境固有idempotency hash HMAC keyを読む。PII漏えい検出は当該payloadを送らずlatchを条件付きで開く。運用者は別途、main queue policyでLambda①実行Roleからの`SendMessage`を明示Denyし、DynamoDB latchとqueue policyの両方を確認する。SQS resource policyはDynamoDB状態を評価できないため、queue policy変更は独立した二次遮断であり、瞬時の原子切替とは扱わない。

DynamoDBのテーブルARN制限はテーブル単位のアクセス制御であり、任意の動的`resourceKey`行をIAMだけで制限できるとは主張しない。Global control行など固定PKには`dynamodb:LeadingKeys`を適用する。動的Group/sequence/failure recordはアプリケーション側のキー構築、条件付き更新、入力検証で境界を守り、`Scan`は全Roleで禁止する。Lambda③のstale lease検出は`GSI1PK=lease#<00..15>`の16 shardと`GSI1SK=leaseUntilEpochMs`への限定Queryで候補を得て、base tableの強整合Get後に条件付き更新する。

IAM policyはResourceをARNで限定する。AWS AppConfig Service Authorization Reference上、Data Planeの`StartConfigurationSession`と`GetLatestConfiguration`はいずれも対象のconfiguration ARN（`arn:...:application/.../environment/.../configuration/...`）へ限定できるため、そのResourceを使用する。`NextPollConfigurationToken`はIAM権限ではなくクライアント側の状態であり、Lambdaのメモリへ保存する。実装時はIAM Policy Simulator/CDK Assertionsで両actionのResource評価を確認し、`Resource:"*"`へのフォールバックは設けない。VPCE endpoint policyも対象AppConfig/SQS/Secrets/Lambda ARNと実行Roleへ限定する。`iam:PassRole`の対象Roleを明示し、IAM Access Analyzer/Policy SimulatorとCDK AssertionsをCIへ追加する。

## 3. API/SSRF防御

転送先は固定設定のみ。絶対URL、host header、proxy header、redirect、IPv4/IPv6 literal、link-local metadata、localhost、RDS/Secretsのポートへの接続を拒否する。HTTP clientはredirect followをOFFにし、connect/read/overall timeoutを設定する。

## 4. ログとデータ保護

CloudWatch Logs、SQS、DLQ、RDS、ECR、Secretsは暗号化を有効化する。LambdaのカスタムメトリクスはEMFをCloudWatch Logsへ出力し、NATなしのCommon VPCでもLogs Interface Endpointだけで成立させる。Phase 2ではSQS/DLQをAWS管理SQSキーで開始し、CMKへ変更する場合は`kms:GenerateDataKey`、`kms:Decrypt`、`kms:DescribeKey`をproducer/consumer/operatorと対象queue ARNへ限定したkey policy、`kms:ViaService=sqs.<region>.amazonaws.com`、暗号化コンテキスト、CDK Assertionsを先に追加する。AWS管理キー利用時もSQS queue policy/VPCE policyはqueue ARNとRole ARNを限定する。ALB access logはraw request URLを保存するため、Phase 0ラボのInternal ALBではaccess loggingを無効化し、Service BのPIIサニタイズ済みJSONログとALB CloudWatch metricsだけを使う。実運用でALB access logを有効化する場合は、Failover用ALBを分離して同様にURIを保存しない設定を承認する。API Gateway Access Logは固定allowlistの`requestId`、`status`、`latency`、`integrationStatus`だけを出力する。業務APIのExecution LogはOFF、Data tracingも常にOFFとし、URL query、path parameter、Authorization、body、integration responseをCloudWatchへ出力しない。ログバケット/Log Groupは7日以下の検証保持、Block Public Access、最小IAM、KMS、削除確認を設定する。

## 5. GitHub OIDC

信頼ポリシーは`aud=sts.amazonaws.com`と、次のような対象Environmentの`sub`を`StringEquals`で指定する。

```json
{
  "Condition": {
    "StringEquals": {
      "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
      "token.actions.githubusercontent.com:sub": "repo:tiri641/api-mirroring-lab:environment:production"
    }
  }
}
```

UAT/ProductionでRoleを分離し、Production Environmentはprotected branchを`main`だけに限定する。fork、PR、別branchはAssumeRole不可。固定workflow、GitHub Environment approval、Actions concurrency、最小のECR/CloudFormation/iam:PassRole対象ARNを必須とし、OIDC trust policy変更はCode OwnerレビューとCloudTrail監査を要求する。workflowには`id-token: write`を明示し、その他の権限は原則readにする。

UAT Roleの`sub`は`repo:tiri641/api-mirroring-lab:environment:uat`、Production Roleの`sub`は`repo:tiri641/api-mirroring-lab:environment:production`に固定する。workflowは`permissions: contents: read`を基本にし、第三者Actionを完全SHA固定する。`iam:PassRole`はStatementを分離し、ECS task execution/task roleとLambda execution roleには`iam:PassedToService`をそれぞれ`ecs-tasks.amazonaws.com`/`lambda.amazonaws.com`へ限定する。CloudFormation service roleを使う場合は、別Statementで対象CloudFormation execution role ARNだけを`iam:PassedToService=cloudformation.amazonaws.com`として許可し、CloudFormation execution role自身の権限も対象stack/resourceへ絞る。CloudFormation権限は対象stack ARN、ECRは対象repository ARN、Productionは承認済みimage digestと変更セットの検証後だけを許可する。GitHub Roleは変更セットの作成・承認済み実行だけを行い、委譲経路とPassRole受け手をCDKで固定する。UAT/ProductionのEnvironmentには別々のprotected branch、reviewer、concurrency groupを設定する。

## 6. AppConfig・Fault Injectionの境界

AppConfig writer Roleは実行Roleから分離し、configuration profile、environment、JSON Schema、許可されたversionだけを書き込める。Lambda①はAppConfigの文字列をURLやコードとして解釈せず、有限のroute/masking policy IDだけを検証する。取得・署名・schema・version・期限検証の失敗時は常にfail-closedでSQS登録を停止し、last-known-goodを実行に使わない。変更は承認・CloudTrail・version固定とセットで扱う。

Fault Injectionは本番とは別の専用検証AWSアカウントでのみ許可する。同一アカウントの`Environment=lab` Roleは採用しない。対象リソースARNをallowlist化し、検証アカウントのIAM policy、Organizations SCP/Deny、期限付きsession tag、承認チケット、CloudTrail監査を組み合わせる。ProductionアカウントにはFault Injection、RDS停止、ECS停止、Secret変更を全Fault Injection主体に対して明示的にDenyする。非認証・期限切れ・対象外ARNの起動を拒否する。今回のPrivate Hosted Zone FailoverはCloudWatch metric health check方式のため、Private Endpoint Health Check Source用service-linked roleと`iam:CreateServiceLinkedRole`権限は作成しない。
