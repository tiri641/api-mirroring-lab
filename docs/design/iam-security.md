# IAM・セキュリティ設計

## 1. Secret分離

| Secret | 参照主体 | 用途 |
|---|---|---|
| `prod/service-a/client-token` | Service Aのserver-only実行Role、Lambda①、Prod ECS task | 直接Failover時のclient Bearer。ブラウザ・Next.js client bundleへ絶対に露出しない |
| `prod/service-b/relay-token` | Lambda①、Prod ECS task | Relay専用の内部Bearer。Service Aからは読めない |
| `uat/service-b/relay-token` | Lambda②、UAT ECS task | UAT relay専用Bearer。Service A/Prodからは読めない |
| `mirroring/hmac/key` | Lambda① | 決定的マスキング。14日保持期間中は旧versionも再送検証用に保持 |
| `mirroring/idempotency/key` | Lambda①、Lambda② | Idempotency-Keyのopaque化。14日保持期間中は旧versionも照合可能 |
| `mirroring/group/key` | Lambda①、Lambda② | MessageGroupId生成。queue drain完了までrotation禁止 |
| `prod/db/credentials` | Prod ECS task | Prod RDS |
| `uat/db/credentials` | UAT ECS task | UAT RDS |
| lab CA private key | CI/管理者のみ | 証明書発行。実行Lambdaは参照不可 |

Secrets Manager ARNは環境/用途単位で固定し、Lambdaの平文環境変数へ秘密を置かない。Prod Service Bは直接Failover用client tokenとRelay専用tokenをscope付きで検証するが、UAT tokenは読まない。Lambda①はUAT tokenを読めず、Lambda②はProd token/HMACを読めない。Relay経路ではLambda①が受信したclient tokenをProdへそのまま転送せず、relay tokenへ置換する。

## 2. Role権限

| Role | 許可 | 明示的に禁止/不要 |
|---|---|---|
| Lambda① | Prod ALB HTTPS、SQS SendMessage、`appconfig:StartConfigurationSession`/`appconfig:GetLatestConfiguration`（対象configuration ARN）、Prod client/validator token・HMAC/idempotency/group key read、CloudWatch Logs | SQS receive/delete、UAT token、Route53 change、DB access |
| Lambda② | SQS receive/delete、UAT ALB HTTPS、UAT token read、`appconfig:StartConfigurationSession`/`appconfig:GetLatestConfiguration`、MirrorGroupBlocksのGet/条件付きPut/Update、CloudWatch Logs、自己のESMをDisabledにする`lambda:UpdateEventSourceMapping` | Prod ALB、Prod token/HMAC、Route53 change、DynamoDB Scan、任意Lambda/ESM操作 |
| Lambda③ | Primary/Secondary probe、EMFを含むCloudWatch Logs、Logs、対象ESMの停止 | Route53 record change、業務Secret read、DB write、任意Lambda/ESM操作 |
| ECS Prod | ECR pull、Logs、Prod DB Secret、Prod Bearer validator Secret、Prod RDS | UAT Secret、SQS、Route53 |
| ECS UAT | ECR pull、Logs、UAT DB Secret、UAT Bearer validator Secret、UAT RDS | Prod Secret、SQS write |
| GitHub UAT | ECR push、CDK deploy UAT、Lambda/ECS UAT update | Prod Role、Route53 production change |
| GitHub Prod | Environment承認後のECR promote/CDK prod update | branch/fork外、任意iam/passrole |
| DLQ operator | failure queue/DLQ read、選択的redrive | 全文ログ公開、任意の別queue送信 |

IAM policyはResourceをARNで限定する。AWS AppConfig Service Authorization Reference上、Data Planeの`StartConfigurationSession`と`GetLatestConfiguration`はいずれも対象のconfiguration ARN（`arn:...:application/.../environment/.../configuration/...`）へ限定できるため、そのResourceを使用し、Data PlaneのSDK clientが使う`NextPollConfigurationToken`の更新を許可する。実装時はIAM Policy Simulator/CDK Assertionsで両actionのResource評価を確認し、もし対象リージョンの認可表が異なる場合は`StartConfigurationSession`だけを`Resource:"*"`へ分離し、`aws:ResourceTag`等の条件とVPCE policyで補助制限する。VPCE endpoint policyも対象AppConfig/SQS/Secrets ARNと実行Roleへ限定する。`iam:PassRole`の対象Roleを明示し、IAM Access Analyzer/Policy SimulatorとCDK AssertionsをCIへ追加する。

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

Fault Injectionは本番とは別の専用検証AWSアカウントでのみ許可する。同一アカウントの`Environment=lab` Roleは採用しない。対象リソースARNをallowlist化し、検証アカウントのIAM policy、Organizations SCP/Deny、期限付きsession tag、承認チケット、CloudTrail監査を組み合わせる。ProductionアカウントにはFault Injection、RDS停止、ECS停止、Secret変更を全Fault Injection主体に対して明示的にDenyする。非認証・期限切れ・対象外ARNの起動を拒否する。Private Endpoint Health Check Sourceのservice-linked roleは`AWSServiceRoleForRoute53PrivateHealthChecks`（principal=`route53healthchecks.amazonaws.com`）を使い、`iam:CreateServiceLinkedRole`をCDK実行Roleへ初回作成だけ許可する。Health Check Sourceと関連Health Checkを削除してからのみ、承認済みの`iam:DeleteServiceLinkedRole`を実行する。
