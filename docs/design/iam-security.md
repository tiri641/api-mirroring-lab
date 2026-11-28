# IAM・セキュリティ設計

## 1. Secret分離

| Secret | 参照主体 | 用途 |
|---|---|---|
| `prod/service-b/token` | Lambda①、Service Aの実行Role | 本番認証 |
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

CloudWatch Logs、SQS、DLQ、RDS、ECR、Secretsは暗号化を有効化する。SQS/DLQはKMS key policyとLambda Roleを限定する。API Gateway/ALBのaccess logはURL query/bodyを含めない設定にし、必要な場合は7日以下の検証保持とする。

## 5. GitHub OIDC

信頼ポリシーは`aud=sts.amazonaws.com`と、対象リポジトリ・ブランチ・Environmentの`sub`を指定する。fork/PR/別branchはAssumeRole不可。ProductionはGitHub Environment approvalを必須にし、Actions concurrencyで同時デプロイを一つに制限する。

