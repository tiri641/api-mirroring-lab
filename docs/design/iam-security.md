# IAM・セキュリティ設計

## 1. Secret分離

| Secret | 参照主体 | 用途 |
|---|---|---|
| `prod/service-b/token` | Lambda①、Service Aのserver-only実行Role | 本番認証。ブラウザ・Next.js client bundleへ絶対に露出しない |
| `uat/service-b/token` | Lambda②、UAT ECS | UAT認証 |
| `mirroring/hmac/key` | Lambda① | 決定的マスキング |
| `prod/db/credentials` | Prod ECS task | Prod RDS |
| `uat/db/credentials` | UAT ECS task | UAT RDS |
| lab CA private key | CI/管理者のみ | 証明書発行。実行Lambdaは参照不可 |

Secrets Manager ARNは環境/用途単位で固定し、Lambdaの平文環境変数へ秘密を置かない。Lambda①はUAT tokenを読めず、Lambda②はProd token/HMACを読めない。

## 2. Role権限

| Role | 許可 | 明示的に禁止/不要 |
|---|---|---|
| Lambda① | Prod ALB HTTPS、SQS SendMessage、AppConfig read、Prod token/HMAC read、CloudWatch Logs | SQS receive/delete、UAT token、Route53 change、DB access |
| Lambda② | SQS receive/delete、UAT ALB HTTPS、UAT token read、AppConfig read、CloudWatch Logs | Prod ALB、Prod token/HMAC、Route53 change |
| Lambda③ | Primary/Secondary probe、CloudWatch PutMetricData、Logs | Route53 record change、Secret read、DB write |
| ECS Prod | ECR pull、Logs、Prod DB Secret、Prod RDS | UAT Secret、SQS、Route53 |
| ECS UAT | ECR pull、Logs、UAT DB Secret、UAT RDS | Prod Secret、SQS write |
| GitHub UAT | ECR push、CDK deploy UAT、Lambda/ECS UAT update | Prod Role、Route53 production change |
| GitHub Prod | Environment承認後のECR promote/CDK prod update | branch/fork外、任意iam/passrole |
| DLQ operator | failure queue/DLQ read、選択的redrive | 全文ログ公開、任意の別queue送信 |

IAM policyはResourceをARNで限定し、`iam:PassRole`の対象Roleを明示する。IAM Access Analyzer/Policy SimulatorとCDK AssertionsをCIへ追加する。

## 3. API/SSRF防御

転送先は固定設定のみ。絶対URL、host header、proxy header、redirect、IPv4/IPv6 literal、link-local metadata、localhost、RDS/Secretsのポートへの接続を拒否する。HTTP clientはredirect followをOFFにし、connect/read/overall timeoutを設定する。

## 4. ログとデータ保護

CloudWatch Logs、SQS、DLQ、RDS、ECR、Secretsは暗号化を有効化する。SQS/DLQはKMS key policyとLambda Roleを限定する。ALB access logは受信したrequest URLを記録し得るため、path/queryにはPIIを許可しない契約とする。queryは非PII allowlist、path IDはHMAC済みopaque値だけを許可する。API Gateway data tracingは無効化し、ログバケット/Log Groupは7日以下の検証保持、最小IAM、KMS、削除確認を設定する。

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

UAT/ProductionでRoleを分離し、Production Environmentはprotected branchを`main`だけに限定する。fork、PR、別branchはAssumeRole不可。固定workflow、GitHub Environment approval、Actions concurrency、最小のECR/CloudFormation/iam:PassRole対象ARNを必須とし、OIDC trust policy変更はCode OwnerレビューとCloudTrail監査を要求する。

## 6. AppConfig・Fault Injectionの境界

AppConfig writer Roleは実行Roleから分離し、configuration profile、environment、JSON Schema、許可されたversionだけを書き込める。Lambda①はAppConfigの文字列をURLやコードとして解釈せず、有限のroute/masking policy IDだけを検証する。変更は承認・CloudTrail・version固定・last-known-good期限とセットで扱う。

Fault Injectionは専用の検証AWSアカウントまたは`Environment=lab`専用Roleでのみ許可する。対象リソースARNをallowlist化し、IAM policyの条件キー、SCP/Deny、期限付きsession tag、承認チケット、CloudTrail監査を組み合わせる。Production RoleからFault Injection、RDS停止、ECS停止、Secret変更を明示的にDenyし、非認証・期限切れ・対象外ARNの起動を拒否する。
