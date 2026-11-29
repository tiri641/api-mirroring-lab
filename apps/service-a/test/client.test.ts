import { test } from "node:test";
import { strict as assert } from "node:assert";
import { createClient } from "../lib/client.ts";

test("CRUD sends contract headers and stable IDs across retry", async () => {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const client = createClient({
    baseUrl: "http://localhost:3001",
    token: "test-token",
    fetcher: async (url, init) => {
      calls.push({ url: String(url), init: init! });
      if (calls.length === 1)
        throw new DOMException("timed out", "TimeoutError");
      return new Response(
        JSON.stringify({
          id: "c1c12e4d-7410-4231-a44d-8856a4bd987f",
          version: 1,
        }),
        { status: 201, headers: { "content-type": "application/json" } },
      );
    },
  });
  await client.create({
    name: "Example",
    email: "a@example.invalid",
    phone: "",
    address: "",
  });
  assert.equal(calls.length, 2);
  const a = new Headers(calls[0].init.headers),
    b = new Headers(calls[1].init.headers);
  assert.equal(a.get("idempotency-key"), b.get("idempotency-key"));
  assert.equal(a.get("x-request-id"), b.get("x-request-id"));
  assert.match(a.get("idempotency-key")!, /^[0-9a-f-]{36}$/);
  assert.equal(a.get("authorization"), "Bearer test-token");
  assert.equal(calls[0].init.body, calls[1].init.body);
});

test("rejects arbitrary targets and redirects", async () => {
  assert.throws(() =>
    createClient({ baseUrl: "http://example.com", token: "x" }),
  );
  let redirect: RequestRedirect | undefined;
  const client = createClient({
    baseUrl: "http://localhost:3001",
    token: "x",
    fetcher: async (_url, init) => {
      redirect = init?.redirect;
      return new Response('{"items":[],"nextCursor":null}', { status: 200 });
    },
  });
  await client.list();
  assert.equal(redirect, "error");
});

test("update and delete carry optimistic version", async () => {
  const headers: Headers[] = [];
  const client = createClient({
    baseUrl: "http://localhost:3001",
    token: "x",
    fetcher: async (_url, init) => {
      headers.push(new Headers(init?.headers));
      return new Response(null, { status: 204 });
    },
  });
  const user = {
    id: "c1c12e4d-7410-4231-a44d-8856a4bd987f",
    name: "Example",
    email: "a@example.invalid",
    phone: "",
    address: "",
  };
  await client.update(user, 2);
  await client.remove(user.id, 3);
  assert.deepEqual(
    headers.map((h) => h.get("if-match")),
    ['"user-v2"', '"user-v3"'],
  );
});

test("production rejects local HTTP targets", () => {
  const env = process.env as Record<string, string | undefined>;
  const previous = env.NODE_ENV;
  env.NODE_ENV = "production";
  try {
    assert.throws(() =>
      createClient({ baseUrl: "http://localhost:3001", token: "x" }),
    );
    assert.throws(() =>
      createClient({ baseUrl: "http://service-b:3001", token: "x" }),
    );
    assert.doesNotThrow(() =>
      createClient({ baseUrl: "https://api.example.internal", token: "x" }),
    );
  } finally {
    if (previous === undefined) delete env.NODE_ENV;
    else env.NODE_ENV = previous;
  }
});

test("does not retry security or redirect errors", async () => {
  let calls = 0;
  const client = createClient({
    baseUrl: "http://localhost:3001",
    token: "x",
    fetcher: async () => {
      calls++;
      throw new TypeError("redirect rejected");
    },
  });
  await assert.rejects(() => client.list());
  assert.equal(calls, 1);
});

test("uses a fresh timeout signal on retry", async () => {
  const signals: Array<AbortSignal | null | undefined> = [];
  const client = createClient({
    baseUrl: "http://localhost:3001",
    token: "x",
    fetcher: async (_url, init) => {
      signals.push(init?.signal);
      if (signals.length === 1)
        throw new DOMException("timeout", "TimeoutError");
      return new Response('{"items":[],"nextCursor":null}', { status: 200 });
    },
  });
  await client.list();
  assert.notEqual(signals[0], signals[1]);
});

test("list fetches successive pages and rejects repeated cursors", async () => {
  const cursor = "c1c12e4d-7410-4231-a44d-8856a4bd987f";
  const urls: string[] = [];
  const client = createClient({
    baseUrl: "http://localhost:3001",
    token: "x",
    fetcher: async (url) => {
      urls.push(String(url));
      return new Response(
        JSON.stringify(
          urls.length === 1
            ? { items: [{ id: cursor }], nextCursor: cursor }
            : { items: [{ id: "second" }], nextCursor: null },
        ),
      );
    },
  });
  assert.equal((await client.list()).length, 2);
  assert.equal(new URL(urls[1]).searchParams.get("after"), cursor);
  const broken = createClient({
    baseUrl: "http://localhost:3001",
    token: "x",
    fetcher: async () =>
      new Response(JSON.stringify({ items: [], nextCursor: cursor })),
  });
  await assert.rejects(() => broken.list());
});
