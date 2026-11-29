# Phase 1 ローカル実行

Docker ComposeとNode.js 24を使用する。データはローカル検証用の合成値のみとし、実際の個人情報や認証情報を使用しない。以下の一時認証情報は起動シェル内で生成し、画面、ログ、証跡へ出力しない。

```bash
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"
export SERVICE_B_TOKEN="$(openssl rand -hex 32)"
export SERVICE_B_TOKEN_SHA256="$(printf %s "$SERVICE_B_TOKEN" | sha256sum | cut -d' ' -f1)"
export IDEMPOTENCY_HASH_KEY="$(openssl rand -hex 32)"
export DATABASE_URL="postgresql://lab:$POSTGRES_PASSWORD@postgres:5432/lab"
docker compose up --build -d
```

ブラウザで `http://localhost:3000` を開き、登録、一覧、更新、削除を確認する。Service Aは開発モードのサーバー処理からのみService Bへアクセスする。Service BとUIの公開ポートはlocalhostに限定している。初回起動時にのみPostgreSQLの初期migrationが実行される。既存volumeへの自動migrationは行わない。

```bash
cd tests/e2e
npm ci
npx playwright install --with-deps chromium
npm test
```

Playwrightは起動済みローカル環境を使う。アプリのlint、format、型検査、unitテストはそれぞれの `apps/service-a`、`apps/service-b` で `npm ci`、`npm run lint`、`npm run format:check`、`npm run typecheck`、`npm run test:coverage` を実行する。Service Bの `npm run test:integration` は、専用の空PostgreSQLを用意して `DATABASE_URL` を設定し、migrationをテストから適用する。共有DBに対して実行しない。

終了時は `docker compose down` でコンテナを停止する。volume削除はDBデータを消去するため、内容を確認した上で明示的に行う。ローカル計測はAWS性能の保証ではない。
