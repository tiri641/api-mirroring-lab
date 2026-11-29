import {
  createServer as nodeServer,
  type IncomingMessage,
  type ServerResponse,
} from "node:http";
import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import type { Pool } from "pg";
import { createRequire } from "node:module";
const canonicalize = createRequire(import.meta.url)("canonicalize") as (
  value: unknown,
) => string | undefined;
import { validUser, validUuid, versionFromEtag } from "./validation.ts";

const errors: Record<number, string> = {
  400: "invalid_request",
  401: "unauthorized",
  403: "forbidden",
  404: "not_found",
  409: "idempotency_conflict",
  412: "precondition_failed",
  415: "unsupported_media_type",
  422: "validation_failed",
  500: "internal_error",
};
function reply(
  res: ServerResponse,
  status: number,
  body?: unknown,
  headers: Record<string, string> = {},
) {
  res.writeHead(status, {
    ...(body !== undefined ? { "content-type": "application/json" } : {}),
    ...headers,
  });
  res.end(body === undefined ? undefined : JSON.stringify(body));
}
function fail(res: ServerResponse, status: number) {
  reply(res, status, { code: errors[status] ?? "internal_error" });
}
async function bodyJson(req: IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const part of req) {
    const chunk = Buffer.from(part);
    size += chunk.length;
    if (size > 2_097_152) throw new Error("size");
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString("utf8")) as unknown;
}
function digest(key: string, parts: string[]): string {
  const h = createHmac("sha256", key);
  for (const part of parts) {
    const b = Buffer.from(part);
    const len = Buffer.alloc(4);
    len.writeUInt32BE(b.length);
    h.update(len).update(b);
  }
  return h.digest("hex");
}
export function createServer(pool: Pool, tokenHash: string, hashKey: string) {
  return nodeServer(async (req, res) => {
    const started = performance.now();
    let route = "unknown";
    let errorType = "";
    res.on("finish", () =>
      console.log(
        JSON.stringify({
          correlationId: validUuid(req.headers["x-request-id"])
            ? req.headers["x-request-id"]
            : null,
          routeTemplate: route,
          status: res.statusCode,
          duration: Math.round(performance.now() - started),
          errorType,
        }),
      ),
    );
    try {
      const url = new URL(req.url ?? "/", "http://localhost");
      if (req.method === "GET" && url.pathname === "/healthz") {
        route = "/healthz";
        res.writeHead(200, { "content-type": "text/plain" }).end("ok");
        return;
      }
      if (req.method === "GET" && url.pathname === "/health") {
        route = "/health";
        try {
          await pool.query("SELECT 1");
          res.writeHead(200, { "content-type": "text/plain" }).end("ok");
        } catch {
          res.writeHead(503).end();
        }
        return;
      }
      const match = /^\/users(?:\/([^/]+))?$/.exec(url.pathname);
      route = match ? (match[1] ? "/users/:id" : "/users") : "unknown";
      const auth = /^Bearer (.+)$/.exec(req.headers.authorization ?? "");
      const actual = createHash("sha256")
        .update(auth?.[1] ?? "")
        .digest();
      const expected = Buffer.from(tokenHash, "hex");
      if (
        !auth ||
        expected.length !== actual.length ||
        !timingSafeEqual(actual, expected)
      ) {
        fail(res, 401);
        return;
      }
      if (req.headers["x-mirror-lease"] !== undefined) {
        fail(res, 403);
        return;
      }
      // Relay verification is introduced with the relay; until then no assertion is trusted.
      if (req.headers["x-relay-assertion"] !== undefined)
        errorType = "invalidRelayAssertion";
      if (
        !match ||
        !["GET", "POST", "PUT", "DELETE"].includes(req.method ?? "") ||
        (match[1] && req.method === "POST") ||
        (!match[1] && ["PUT", "DELETE"].includes(req.method ?? ""))
      ) {
        fail(res, 404);
        return;
      }
      if (
        !validUuid(req.headers["x-request-id"]) ||
        (match[1] && !validUuid(match[1]))
      ) {
        fail(res, 400);
        return;
      }
      const method = req.method!;
      const id = match[1];
      const list = method === "GET" && !id;
      const params = url.searchParams;
      const limitValue = params.get("limit");
      const after = params.get("after");
      if (
        (!list && url.search) ||
        (list &&
          ([...params.keys()].some(
            (key) => key !== "limit" && key !== "after",
          ) ||
            params.getAll("limit").length > 1 ||
            params.getAll("after").length > 1 ||
            (limitValue !== null &&
              !/^(?:[1-9]|[1-9][0-9]|100)$/.test(limitValue)) ||
            (after !== null && !validUuid(after))))
      ) {
        fail(res, 400);
        return;
      }
      if (method === "GET") {
        const limit = limitValue === null ? 100 : Number(limitValue);
        const result = await pool.query(
          'SELECT u.id,u.name,u.email,u.phone,u.address,u.created_at AS "createdAt",u.updated_at AS "updatedAt",v.version::int AS version FROM users u JOIN user_resource_versions v ON v.id=u.id WHERE ($1::text IS NULL OR u.id=$1) AND ($2::text IS NULL OR u.id COLLATE "C" > $2 COLLATE "C") ORDER BY u.id COLLATE "C" LIMIT $3',
          [id ?? null, after, list ? limit + 1 : 1],
        );
        if (id && !result.rows.length) {
          fail(res, 404);
          return;
        }
        if (id)
          reply(res, 200, result.rows[0], {
            etag: `"user-v${result.rows[0].version}"`,
          });
        else {
          const items = result.rows.slice(0, limit);
          reply(res, 200, {
            items,
            nextCursor:
              result.rows.length > limit ? items[items.length - 1].id : null,
          });
        }
        return;
      }
      const key = req.headers["idempotency-key"];
      if (!validUuid(key)) {
        fail(res, 400);
        return;
      }
      const version =
        method === "POST" ? null : versionFromEtag(req.headers["if-match"]);
      if (method !== "POST" && version === null) {
        fail(res, 400);
        return;
      }
      let body: unknown;
      if (method !== "DELETE") {
        if (
          !/^application\/json(?:\s*;|$)/i.test(
            req.headers["content-type"] ?? "",
          )
        ) {
          fail(res, 415);
          return;
        }
        try {
          body = await bodyJson(req);
        } catch {
          fail(res, 400);
          return;
        }
        if (!validUser(body, id)) {
          fail(res, 422);
          return;
        }
      }
      const user = body as import("./validation.ts").User | undefined;
      const resourceId = id ?? user!.id;
      const hash = digest(hashKey, [
        method,
        route,
        resourceId,
        "",
        req.headers["content-type"] ?? "",
        req.headers["if-match"] ?? "",
        body === undefined ? "" : (canonicalize(body) ?? ""),
      ]);
      const client = await pool.connect();
      try {
        await client.query("BEGIN");
        const inserted = await client.query(
          "INSERT INTO idempotency_keys (key,method,route_template,request_hash,resource_id,correlation_id,ingress_path) VALUES ($1,$2,$3,$4,$5,$6,$7) ON CONFLICT DO NOTHING RETURNING key",
          [
            key,
            method,
            route,
            hash,
            resourceId,
            req.headers["x-request-id"],
            "direct",
          ],
        );
        if (!inserted.rowCount) {
          const old = await client.query(
            "SELECT request_hash,resource_id,outcome_status,outcome_version FROM idempotency_keys WHERE key=$1",
            [key],
          );
          await client.query("ROLLBACK");
          const row = old.rows[0];
          if (!row || row.request_hash !== hash) {
            fail(res, 409);
            return;
          }
          const v = Number(row.outcome_version);
          reply(
            res,
            row.outcome_status,
            row.outcome_status === 204
              ? undefined
              : { id: row.resource_id, version: v },
            { etag: `"user-v${v}"`, "idempotency-replayed": "true" },
          );
          return;
        }
        let next = 1;
        let status = 201;
        if (method === "POST") {
          const created = await client.query(
            "INSERT INTO user_resource_versions(id,version) VALUES($1,1) ON CONFLICT DO NOTHING RETURNING id",
            [resourceId],
          );
          if (!created.rowCount) {
            await client.query("ROLLBACK");
            fail(res, 422);
            return;
          }
          await client.query(
            "INSERT INTO users(id,name,email,phone,address) VALUES($1,$2,$3,$4,$5)",
            [resourceId, user!.name, user!.email, user!.phone, user!.address],
          );
        } else {
          const current = await client.query(
            "SELECT version,deleted FROM user_resource_versions WHERE id=$1 FOR UPDATE",
            [resourceId],
          );
          if (!current.rowCount || current.rows[0].deleted) {
            await client.query("ROLLBACK");
            fail(res, 404);
            return;
          }
          if (Number(current.rows[0].version) !== version) {
            await client.query("ROLLBACK");
            fail(res, 412);
            return;
          }
          next = version! + 1;
          status = method === "PUT" ? 200 : 204;
          await client.query(
            "UPDATE user_resource_versions SET version=$2,deleted=$3,updated_at=now() WHERE id=$1",
            [resourceId, next, method === "DELETE"],
          );
          if (method === "PUT")
            await client.query(
              "UPDATE users SET name=$2,email=$3,phone=$4,address=$5,updated_at=now() WHERE id=$1",
              [resourceId, user!.name, user!.email, user!.phone, user!.address],
            );
          else
            await client.query("DELETE FROM users WHERE id=$1", [resourceId]);
        }
        await client.query(
          "UPDATE idempotency_keys SET outcome_status=$2,outcome_version=$3,completed_at=now() WHERE key=$1",
          [key, status, next],
        );
        await client.query("COMMIT");
        reply(
          res,
          status,
          status === 204 ? undefined : { id: resourceId, version: next },
          { etag: `"user-v${next}"`, "idempotency-replayed": "false" },
        );
      } catch (e) {
        await client.query("ROLLBACK").catch(() => {});
        throw e;
      } finally {
        client.release();
      }
    } catch {
      errorType = "internal_error";
      if (!res.headersSent) fail(res, 500);
      else res.destroy();
    }
  });
}
