import { test } from "node:test";
import { strict as assert } from "node:assert";
import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import pg from "pg";
import { createServer } from "../src/http.ts";

test("pagination bounds response bytes and preserves all Unicode records", async () => {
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
    createHash("sha256").update("synthetic").digest("hex"),
    "integration-only-key",
  );
  const ids = Array.from({ length: 101 }, () => randomUUID()).sort();
  try {
    for (const [index, id] of ids.entries()) {
      await pool.query(
        "INSERT INTO user_resource_versions(id,version) VALUES($1,1)",
        [id],
      );
      const escape = index % 2 === 0;
      await pool.query(
        "INSERT INTO users(id,name,email,phone,address) VALUES($1,$2,$3,$4,$5)",
        [
          id,
          "😀".repeat(100),
          `${"a".repeat(240)}@example.test`,
          (escape ? "\u0001" : "😀").repeat(32),
          (escape ? "\u0001" : "😀").repeat(256),
        ],
      );
    }
    await new Promise<void>((resolve) =>
      server.listen(0, "127.0.0.1", resolve),
    );
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("no port");
    const base = `http://127.0.0.1:${address.port}`;
    const headers = {
      authorization: "Bearer synthetic",
      "x-request-id": randomUUID(),
    };
    const first = await fetch(`${base}/users`, { headers });
    assert.equal(first.status, 200);
    const bytes = await first.text();
    assert.ok(Buffer.byteLength(bytes) < 2 * 1024 * 1024);
    const page = JSON.parse(bytes) as {
      items: { id: string }[];
      nextCursor: string | null;
    };
    assert.deepEqual(
      page.items.map((x) => x.id),
      ids.slice(0, 100),
    );
    assert.equal(page.nextCursor, ids[99]);
    const second = await fetch(
      `${base}/users?limit=100&after=${page.nextCursor}`,
      { headers },
    );
    assert.equal(second.status, 200);
    const tail = (await second.json()) as {
      items: { id: string }[];
      nextCursor: string | null;
    };
    assert.deepEqual(
      tail.items.map((x) => x.id),
      ids.slice(100),
    );
    assert.equal(tail.nextCursor, null);
    for (const query of [
      "limit=0",
      "limit=101",
      "limit=1.5",
      "after=invalid",
    ]) {
      assert.equal(
        (await fetch(`${base}/users?${query}`, { headers })).status,
        400,
        query,
      );
    }
    const postHeaders = {
      ...headers,
      "content-type": "application/json",
      "idempotency-key": randomUUID(),
    };
    const body = {
      id: randomUUID(),
      name: "😀".repeat(101),
      email: "x@example.test",
      phone: "",
      address: "",
    };
    assert.equal(
      (
        await fetch(`${base}/users`, {
          method: "POST",
          headers: postHeaders,
          body: JSON.stringify(body),
        })
      ).status,
      422,
    );
  } finally {
    if (server.listening)
      await new Promise<void>((resolve, reject) =>
        server.close((error) => (error ? reject(error) : resolve())),
      );
    await pool.query("DELETE FROM users WHERE id = ANY($1::text[])", [ids]);
    await pool.query(
      "DELETE FROM user_resource_versions WHERE id = ANY($1::text[])",
      [ids],
    );
    await pool.end();
  }
});
