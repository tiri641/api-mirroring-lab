export type User = {
  id: string;
  name: string;
  email: string;
  phone: string;
  address: string;
};
const uuid =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
export function validUuid(value: unknown): value is string {
  return typeof value === "string" && uuid.test(value);
}
export function versionFromEtag(value: unknown): number | null {
  if (typeof value !== "string") return null;
  const match = /^"user-v([1-9][0-9]*)"$/.exec(value);
  if (!match) return null;
  const version = Number(match[1]);
  return Number.isSafeInteger(version) ? version : null;
}
export function validUser(value: unknown, id?: string): value is User {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const u = value as Record<string, unknown>;
  if (Object.keys(u).sort().join(",") !== "address,email,id,name,phone")
    return false;
  return (
    validUuid(u.id) &&
    (id === undefined || id === u.id) &&
    typeof u.name === "string" &&
    [...u.name].length >= 1 &&
    [...u.name].length <= 100 &&
    typeof u.email === "string" &&
    [...u.email].length <= 254 &&
    /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(u.email) &&
    typeof u.phone === "string" &&
    [...u.phone].length <= 32 &&
    typeof u.address === "string" &&
    [...u.address].length <= 256
  );
}
