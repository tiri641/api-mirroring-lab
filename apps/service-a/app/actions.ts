"use server";

import { revalidatePath } from "next/cache";
import { createClient, type UserFields } from "../lib/client";

function client() {
  return createClient({
    baseUrl: process.env.SERVICE_B_BASE_URL ?? "",
    token: process.env.SERVICE_B_TOKEN ?? "",
  });
}
function fields(data: FormData): UserFields {
  return {
    name: String(data.get("name") ?? ""),
    email: String(data.get("email") ?? ""),
    phone: String(data.get("phone") ?? ""),
    address: String(data.get("address") ?? ""),
  };
}
export async function createUser(data: FormData) {
  await client().create(fields(data));
  revalidatePath("/");
}
export async function updateUser(data: FormData) {
  await client().update(
    { id: String(data.get("id") ?? ""), ...fields(data) },
    Number(data.get("version")),
  );
  revalidatePath("/");
}
export async function deleteUser(data: FormData) {
  await client().remove(
    String(data.get("id") ?? ""),
    Number(data.get("version")),
  );
  revalidatePath("/");
}
