import { test } from "node:test";
import { strict as assert } from "node:assert";
import { createServer } from "../src/http.ts";
import { createHash } from "node:crypto";

test("health is public and user endpoints require a valid bearer", async () => {
  const server = createServer(
    { query: async () => ({ rows: [] }) } as never,
    createHash("sha256").update("synthetic").digest("hex"),
    "test-key",
  );
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("no port");
    const url = `http://127.0.0.1:${address.port}`;
    assert.equal((await fetch(`${url}/healthz`)).status, 200);
    assert.equal((await fetch(`${url}/users`)).status, 401);
  } finally {
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
  }
});

test("rejects a mirror lease and safely records an invalid relay assertion without PII", async () => {
  const logs: string[] = [];
  const original = console.log;
  console.log = (...args: unknown[]) => {
    logs.push(args.join(" "));
  };
  const server = createServer(
    { query: async () => ({ rows: [] }) } as never,
    createHash("sha256").update("synthetic").digest("hex"),
    "test-key",
  );
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("no port");
    const base = `http://127.0.0.1:${address.port}`;
    const headers = {
      authorization: "Bearer synthetic",
      "x-request-id": "123e4567-e89b-42d3-a456-426614174000",
    };
    assert.equal(
      (
        await fetch(`${base}/users`, {
          headers: { ...headers, "x-mirror-lease": "synthetic-lease-secret" },
        })
      ).status,
      403,
    );
    assert.equal(
      (
        await fetch(`${base}/users`, {
          headers: {
            ...headers,
            "x-relay-assertion": "synthetic-assertion-secret",
          },
        })
      ).status,
      200,
    );
    assert.ok(
      logs.some(
        (line) => JSON.parse(line).errorType === "invalidRelayAssertion",
      ),
    );
    const joined = logs.join("\n");
    for (const value of [
      "synthetic-lease-secret",
      "synthetic-assertion-secret",
      "Bearer synthetic",
    ])
      assert.equal(joined.includes(value), false);
  } finally {
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
    console.log = original;
  }
});

test("public API validates headers and payloads and returns sanitized error schemas", async () => {
  const pool = { query: async () => ({ rows: [] }) };
  const server = createServer(
    pool as never,
    createHash("sha256").update("synthetic").digest("hex"),
    "test-key",
  );
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    if (!address || typeof address === "string") throw Error("no port");
    const base = `http://127.0.0.1:${address.port}`;
    const id = "123e4567-e89b-42d3-a456-426614174000";
    const headers = {
      authorization: "Bearer synthetic",
      "x-request-id": id,
      "idempotency-key": id,
    };
    const cases: Array<{
      path: string;
      init: RequestInit;
      status: number;
      code: string;
    }> = [
      { path: "/users", init: {}, status: 401, code: "unauthorized" },
      { path: "/missing", init: { headers }, status: 404, code: "not_found" },
      {
        path: "/users?unexpected=x",
        init: { headers },
        status: 400,
        code: "invalid_request",
      },
      {
        path: "/users/bad-id",
        init: { headers },
        status: 400,
        code: "invalid_request",
      },
      {
        path: `/users/${id}`,
        init: { headers },
        status: 404,
        code: "not_found",
      },
      {
        path: "/users",
        init: {
          method: "POST",
          headers: { ...headers, "idempotency-key": "invalid" },
        },
        status: 400,
        code: "invalid_request",
      },
      {
        path: "/users",
        init: { method: "POST", headers },
        status: 415,
        code: "unsupported_media_type",
      },
      {
        path: "/users",
        init: {
          method: "POST",
          headers: { ...headers, "content-type": "application/json" },
          body: "{",
        },
        status: 400,
        code: "invalid_request",
      },
      {
        path: "/users",
        init: {
          method: "POST",
          headers: { ...headers, "content-type": "application/json" },
          body: JSON.stringify({ name: "sensitive-marker" }),
        },
        status: 422,
        code: "validation_failed",
      },
      {
        path: `/users/${id}`,
        init: {
          method: "DELETE",
          headers: { ...headers, "if-match": '"user-v0"' },
        },
        status: 400,
        code: "invalid_request",
      },
      {
        path: `/users/${id}`,
        init: {
          method: "PUT",
          headers: {
            ...headers,
            "if-match": '"user-v1"',
            "content-type": "application/json",
          },
          body: JSON.stringify({
            id: "223e4567-e89b-42d3-a456-426614174000",
            name: "X",
            email: "x@example.test",
            phone: "",
            address: "",
          }),
        },
        status: 422,
        code: "validation_failed",
      },
    ];
    for (const item of cases) {
      const response = await fetch(base + item.path, item.init);
      assert.equal(response.status, item.status, item.path);
      assert.match(
        response.headers.get("content-type") ?? "",
        /^application\/json/,
      );
      assert.deepEqual(await response.json(), { code: item.code });
    }
  } finally {
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
  }
});
