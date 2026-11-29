import { createClient, type User } from "../lib/client";
import { createUser, updateUser, deleteUser } from "./actions";

export const dynamic = "force-dynamic";
function Fields({ user }: { user?: User }) {
  return (
    <>
      <label>
        名前{" "}
        <input name="name" required maxLength={100} defaultValue={user?.name} />
      </label>{" "}
      <label>
        メール{" "}
        <input
          name="email"
          type="email"
          required
          maxLength={254}
          defaultValue={user?.email}
        />
      </label>{" "}
      <label>
        電話 <input name="phone" maxLength={32} defaultValue={user?.phone} />
      </label>{" "}
      <label>
        住所{" "}
        <input name="address" maxLength={256} defaultValue={user?.address} />
      </label>{" "}
    </>
  );
}
export default async function Page() {
  const client = createClient({
    baseUrl: process.env.SERVICE_B_BASE_URL ?? "",
    token: process.env.SERVICE_B_TOKEN ?? "",
  });
  const users = await client.list();
  return (
    <>
      <h1>ユーザー管理</h1>
      <h2>新規登録</h2>
      <form action={createUser}>
        <Fields />
        <button type="submit">登録</button>
      </form>
      <h2>ユーザー一覧</h2>
      {users.length === 0 && <p>ユーザーはいません。</p>}
      {users.map((user) => (
        <section key={user.id}>
          <form action={updateUser}>
            <input type="hidden" name="id" value={user.id} />
            <input type="hidden" name="version" value={user.version} />
            <Fields user={user} />
            <button type="submit">更新</button>
          </form>
          <form action={deleteUser}>
            <input type="hidden" name="id" value={user.id} />
            <input type="hidden" name="version" value={user.version} />
            <button type="submit">削除</button>
          </form>
        </section>
      ))}
    </>
  );
}
