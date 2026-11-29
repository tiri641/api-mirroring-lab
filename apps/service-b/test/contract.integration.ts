import { test } from "node:test";
import { strict as assert } from "node:assert";
import { createHash, randomUUID } from "node:crypto";
import { spawnSync } from "node:child_process";
import { readFile } from "node:fs/promises";
import pg from "pg";
import { createServer } from "../src/http.ts";

test("real HTTP CRUD conforms to OpenAPI and rejects a schema mutation", async () => {
  if (!process.env.DATABASE_URL) throw new Error("DATABASE_URL is required");
  const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });
  if (
    !(await pool.query("SELECT to_regclass('public.users') AS users")).rows[0]
      .users
  ) {
    await pool.query(
      await readFile(
        new URL("../migrations/001_initial.sql", import.meta.url),
        "utf8",
      ),
    );
  }
  const server = createServer(
    pool,
    createHash("sha256").update("syntsynthetic").digest("hex"),
    "integration-only-key",
  );
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("no port");
  const base = `http://127.0.0.1:${address.port}`;
  const id = randomUUID();
  const user = {
    id,
    name: "Example",
    email: "test@example.test",
    phone: "",
    address: "",
  };
  const exchanges: object[] = [];
  async function exchange(
    method: string,
    path: string,
    status: number,
    body?: object,
    version?: number,
  ) {
    const request_headers: Record<string, string> = {
      authorization: "Bearer syntsynthetic",
      "x-request-id": randomUUID(),
    };
    if (method !== "GET") request_headers["idempotency-key"] = randomUUID();
    if (body) request_headers["content-type"] = "application/json";
    if (version) request_headers["if-match"] = `"user-v${version}"`;
    const res = await fetch(base + path, {
      method,
      headers: request_headers,
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    assert.equal(res.status, status);
    const raw = await res.text();
    exchanges.push({
      method,
      path:
        new URL(path, "https://contract.example").pathname === "/users"
          ? "/users"
          : "/users/{id}",
      request_url: path,
      path_id: id,
      request_headers,
      ...(body ? { request_body: body } : {}),
      status: res.status,
      response_headers: Object.fromEntries(res.headers),
      ...(raw ? { response_body: JSON.parse(raw) } : {}),
    });
  }
  try {
    await exchange("POST", "/users", 201, user);
    await exchange("GET", `/users/${id}`, 200);
    await exchange("GET", "/users", 200);
    await exchange("GET", `/users?limit=100&after=${id}`, 200);
    await exchange("PUT", `/users/${id}`, 200, { ...user, name: "Updated" }, 1);
    await exchange("DELETE", `/users/${id}`, 204, undefined, 2);
    await exchange("GET", `/users/${id}`, 404);
    const script = new URL("./contract_check.py", import.meta.url).pathname;
    const run = (args: string[]) =>
      spawnSync("python3", [script, ...args], {
        input: JSON.stringify(exchanges),
        encoding: "utf8",
      });
    const baseline = run([]);
    assert.equal(baseline.status, 0, baseline.stderr);
    const mutation = run(["--mutate"]);
    assert.notEqual(mutation.status, 0);
    assert.match(mutation.stderr, /999/);
    const limitMutation = run(["--mutate-pagination-limit"]);
    assert.notEqual(limitMutation.status, 0);
    const cursorMutation = run(["--mutate-pagination-cursor"]);
    assert.notEqual(cursorMutation.status, 0);
    const responseMutation = run(["--mutate-pagination-response"]);
    assert.notEqual(responseMutation.status, 0);
  } finally {
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
    await pool.end();
  }
});
