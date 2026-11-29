import pg from "pg";
import { createServer } from "./http.ts";
const { DATABASE_URL, SERVICE_B_TOKEN_SHA256, IDEMPOTENCY_HASH_KEY } =
  process.env;
if (
  !DATABASE_URL ||
  !SERVICE_B_TOKEN_SHA256 ||
  !/^[0-9a-f]{64}$/i.test(SERVICE_B_TOKEN_SHA256) ||
  !IDEMPOTENCY_HASH_KEY
)
  throw new Error("Required service configuration is missing or invalid");
const pool = new pg.Pool({
  connectionString: DATABASE_URL,
  statement_timeout: 5000,
  idle_in_transaction_session_timeout: 5000,
});
createServer(pool, SERVICE_B_TOKEN_SHA256, IDEMPOTENCY_HASH_KEY).listen(
  Number(process.env.PORT ?? 3001),
  "0.0.0.0",
);
