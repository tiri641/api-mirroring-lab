import { test } from "node:test";
import { strict as assert } from "node:assert";
import { randomUUID, createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import pg from "pg";
import { createServer } from "../src/http.ts";

test("PostgreSQL mutation, replay, concurrency, rollback, and tombstone", async () => {
  if (!process.env.DATABASE_URL) throw new Error("DATABASE_URL is required");
  const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });
  await pool.query(
    await readFile(
      new URL("../migrations/001_initial.sql", import.meta.url),
      "utf8",
    ),
  );
  const server = createServer(
    pool,
    createHash("sha256").update("synthetic").digest("hex"),
    "integration-only-key",
  );
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const addr = server.address();
  if (!addr || typeof addr === "string") throw Error("no port");
  const base = `http://127.0.0.1:${addr.port}`;
  const id = randomUUID();
  const user = {
    id,
    name: "Example",
    email: "test@example.test",
    phone: "",
    address: "",
  };
  const request = async (
    method: string,
    path: string,
    key: string,
    data?: unknown,
    etag?: string,
  ) =>
    fetch(base + path, {
      method,
      headers: {
        authorization: "Bearer synthetic",
        "x-request-id": randomUUID(),
        "idempotency-key": key,
        ...(data ? { "content-type": "application/json" } : {}),
        ...(etag ? { "if-match": etag } : {}),
      },
      ...(data ? { body: JSON.stringify(data) } : {}),
    });
  try {
    const key = randomUUID();
    const first = await request("POST", "/users", key, user);
    assert.equal(first.status, 201);
    assert.equal(first.headers.get("etag"), '"user-v1"');
    assert.equal(first.headers.get("idempotency-replayed"), "false");
    assert.deepEqual(await first.json(), { id, version: 1 });
    const getHeaders = {
      authorization: "Bearer synthetic",
      "x-request-id": randomUUID(),
    };
    const loaded = await fetch(`${base}/users/${id}`, { headers: getHeaders });
    assert.equal(loaded.status, 200);
    assert.equal(loaded.headers.get("etag"), '"user-v1"');
    const loadedUser = (await loaded.json()) as Record<string, unknown>;
    assert.equal(loadedUser.id, id);
    assert.equal(loadedUser.version, 1);
    const list = await fetch(`${base}/users`, { headers: getHeaders });
    assert.equal(list.status, 200);
    assert.equal(((await list.json()) as { items: unknown[] }).items.length, 1);
    const replay = await request("POST", "/users", key, user);
    assert.equal(replay.status, 201);
    assert.equal(replay.headers.get("idempotency-replayed"), "true");
    const reordered = {
      address: "",
      phone: "",
      email: "test@example.test",
      name: "Example",
      id,
    };
    assert.equal(
      (await request("POST", "/users", key, reordered)).headers.get(
        "idempotency-replayed",
      ),
      "true",
    );
    assert.equal(
      (await request("POST", "/users", key, { ...user, name: "Changed" }))
        .status,
      409,
    );
    await pool.query(
      `CREATE FUNCTION force_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.name = 'RollbackMarker' THEN RAISE EXCEPTION 'injected'; END IF; RETURN NEW; END $$; CREATE TRIGGER force_failure BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION force_failure()`,
    );
    const failedKey = randomUUID();
    const originalLog = console.log;
    const captured: string[] = [];
    console.log = (...values: unknown[]) => {
      captured.push(values.join(" "));
    };
    try {
      assert.equal(
        (
          await request(
            "PUT",
            `/users/${id}`,
            failedKey,
            { ...user, name: "RollbackMarker" },
            '"user-v1"',
          )
        ).status,
        500,
      );
      assert.equal(captured.join("\n").includes("RollbackMarker"), false);
      assert.equal(captured.join("\n").includes(user.email), false);
      assert.equal(captured.join("\n").includes("synthetic"), false);
    } finally {
      console.log = originalLog;
    }
    const rolledBack = await pool.query(
      "SELECT (SELECT count(*)::int FROM idempotency_keys WHERE key=$1) AS keys, (SELECT version::int FROM user_resource_versions WHERE id=$2) AS version, (SELECT name FROM users WHERE id=$2) AS name",
      [failedKey, id],
    );
    assert.deepEqual(rolledBack.rows[0], {
      keys: 0,
      version: 1,
      name: "Example",
    });
    const writes = await Promise.all([
      request(
        "PUT",
        `/users/${id}`,
        randomUUID(),
        { ...user, name: "One" },
        '"user-v1"',
      ),
      request(
        "PUT",
        `/users/${id}`,
        randomUUID(),
        { ...user, name: "Two" },
        '"user-v1"',
      ),
    ]);
    assert.deepEqual(writes.map((x) => x.status).sort(), [200, 412]);
    const deleteKey = randomUUID();
    const deleted = await request(
      "DELETE",
      `/users/${id}`,
      deleteKey,
      undefined,
      '"user-v2"',
    );
    assert.equal(deleted.status, 204);
    assert.equal(deleted.headers.get("etag"), '"user-v3"');
    assert.equal(await deleted.text(), "");
    const deleteReplay = await request(
      "DELETE",
      `/users/${id}`,
      deleteKey,
      undefined,
      '"user-v2"',
    );
    assert.equal(deleteReplay.status, 204);
    assert.equal(deleteReplay.headers.get("idempotency-replayed"), "true");
    assert.equal(deleteReplay.headers.get("etag"), '"user-v3"');
    assert.equal(
      (await fetch(`${base}/users/${id}`, { headers: getHeaders })).status,
      404,
    );
    assert.equal(
      (await request("POST", "/users", randomUUID(), user)).status,
      422,
    );
    const db = await pool.query(
      "SELECT v.version,v.deleted,(SELECT count(*)::int FROM users) AS users,(SELECT count(*)::int FROM idempotency_keys) AS keys FROM user_resource_versions v WHERE v.id=$1",
      [id],
    );
    assert.deepEqual(
      { ...db.rows[0], version: Number(db.rows[0].version) },
      { version: 3, deleted: true, users: 0, keys: 3 },
    );
  } finally {
    await new Promise<void>((resolve, reject) =>
      server.close((err) => (err ? reject(err) : resolve())),
    );
    await pool.end();
  }
});
