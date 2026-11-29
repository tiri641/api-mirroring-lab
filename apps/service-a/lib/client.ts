import { randomUUID } from "node:crypto";

export type UserFields = {
  name: string;
  email: string;
  phone: string;
  address: string;
};
export type User = UserFields & {
  id: string;
  version: number;
  createdAt: string;
  updatedAt: string;
};
type Fetcher = typeof fetch;
type Config = { baseUrl: string; token: string; fetcher?: Fetcher };
const allowedOrigins = new Set([
  "http://localhost:3001",
  "http://service-b:3001",
  "https://api.example.internal",
]);
const uuid =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function createClient({ baseUrl, token, fetcher = fetch }: Config) {
  const url = new URL(baseUrl);
  if (
    !allowedOrigins.has(url.origin) ||
    (process.env.NODE_ENV === "production" && url.protocol !== "https:") ||
    url.username ||
    url.password ||
    url.pathname !== "/" ||
    url.search ||
    url.hash ||
    !token
  )
    throw new Error("Invalid Service B configuration");
  const base = url.origin;
  async function request(
    path: string,
    method: string,
    body?: object,
    version?: number,
  ): Promise<Response> {
    const headers = new Headers({
      Authorization: `Bearer ${token}`,
      "X-Request-ID": randomUUID(),
    });
    if (method !== "GET") headers.set("Idempotency-Key", randomUUID());
    if (body) headers.set("Content-Type", "application/json");
    if (version !== undefined) {
      if (!Number.isSafeInteger(version) || version < 1)
        throw new Error("Invalid version");
      headers.set("If-Match", `"user-v${version}"`);
    }
    const init: RequestInit = {
      method,
      headers,
      redirect: "error",
      cache: "no-store",
    };
    if (body) init.body = JSON.stringify(body);
    let response: Response;
    try {
      response = await fetcher(base + path, {
        ...init,
        signal: AbortSignal.timeout(5000),
      });
    } catch (error) {
      if (!(error instanceof DOMException) || error.name !== "TimeoutError")
        throw error;
      response = await fetcher(base + path, {
        ...init,
        signal: AbortSignal.timeout(5000),
      });
    }
    if (!response.ok)
      throw new Error(`Service B request failed (${response.status})`);
    return response;
  }
  function path(id: string) {
    if (!uuid.test(id)) throw new Error("Invalid user ID");
    return `/users/${id}`;
  }
  return {
    async list(): Promise<User[]> {
      const users: User[] = [];
      const seen = new Set<string>();
      let cursor: string | null = null;
      do {
        const query = cursor ? `?after=${encodeURIComponent(cursor)}` : "";
        const response = await request(`/users${query}`, "GET");
        const page = (await response.json()) as {
          items: User[];
          nextCursor: string | null;
        };
        if (
          !Array.isArray(page.items) ||
          (page.nextCursor !== null &&
            (typeof page.nextCursor !== "string" ||
              !uuid.test(page.nextCursor) ||
              seen.has(page.nextCursor)))
        )
          throw new Error("Invalid Service B pagination response");
        users.push(...page.items);
        cursor = page.nextCursor;
        if (cursor) seen.add(cursor);
      } while (cursor);
      return users;
    },
    async get(id: string): Promise<User> {
      const response = await request(path(id), "GET");
      return (await response.json()) as User;
    },
    async create(fields: UserFields): Promise<void> {
      await request("/users", "POST", { id: randomUUID(), ...fields });
    },
    async update(
      user: UserFields & { id: string },
      version: number,
    ): Promise<void> {
      await request(path(user.id), "PUT", user, version);
    },
    async remove(id: string, version: number): Promise<void> {
      await request(path(id), "DELETE", undefined, version);
    },
  };
}
