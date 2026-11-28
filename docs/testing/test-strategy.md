# TDD・テスト戦略

## 1. ループ

各機能で次の記録を残す。

1. Red: 実装前に期待動作テストを追加し、意図した失敗を確認。
2. Green: 最小実装、対象テストと関連回帰テストを実行。
3. Refactor: 責務・命名・重複を整理し、同じテストを再実行。
4. Review: Code/Security/SRE/QA/Costの必要な役割が独立確認。

## 2. 層別

| 層 | 対象 | ツール/証跡 |
|---|---|---|
| Unit | HMAC、mask、route、header、error/retry、IDs、config、log sanitize | Vitest、coverage |
| Integration | Service B + PostgreSQL、transaction、idempotency、migration | Testcontainers PostgreSQL |
| Relay integration | Lambda①のprod response優先、SQS message、timeout/failure | in-memory fake + LocalStackは補助 |
| Forwarder integration | SQS event、partial failure、retry、DLQ、UAT HTTP | fake server + SQS contract |
| Contract | Prod/UATの同一API schema/status/auth | OpenAPI/TypeScript contract test |
| Infrastructure | VPC/route/SG/RDS private/SQS FIFO/IAM/alarms | CDK Assertions、cdk synth |
| E2E | Service A → Prod response → UAT DB | Playwright + API test |
| Performance | direct/relay/mirror/UAT delay/queue backlog | k6、p50/p95/p99/error/throughput |
| Resilience | Lambda faults, UAT stop, RDS fail, failover/failback | fault injection script、承認済AWSのみ |

## 3. 重要なRedケース

- 未認証は本番/UAT/SQSへ到達しない。
- AppConfig取得失敗は本番継続・UAT停止。
- mask失敗/SQS timeoutは本番レスポンスを保持し、fire-and-forgetしない。
- 429/5xx/timeoutのみ4 HTTP試行、400/401/403/404は即隔離。
- 同じIdempotency-Keyの再送でDB効果が1回。
- 同一MessageGroupの順序、異なるGroupの並列。
- 生PII/token/bodyがログ/SQS/DLQにない。
- `Host`/absolute URLでSSRFできない。
- Route 53のPrimary/Secondaryの証明書、auth、contractが一致する。

## 4. CI Gate案

`npm ci` → lint → format check → typecheck → unit/coverage → integration → contract → CDK Assertions → cdk synth → Docker build → dependency audit → Service A freeze check。AWS deployは別workflowで、Environment approval後だけ実行する。

カバレッジ目標は全体80%以上、mask/idempotency/error分類/route/authなど重要処理90%以上。ただし数値達成だけのテストは追加しない。

