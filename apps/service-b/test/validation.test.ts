import { describe, it } from "node:test";
import { strict as assert } from "node:assert";
import { validUser, validUuid, versionFromEtag } from "../src/validation.ts";

describe("public contract validation", () => {
  it("accepts only UUID v4 identifiers", () => {
    assert.equal(validUuid("123e4567-e89b-42d3-a456-426614174000"), true);
    assert.equal(validUuid("123e4567-e89b-12d3-a456-426614174000"), false);
  });
  it("requires exact user fields and path identity", () => {
    const user = {
      id: "123e4567-e89b-42d3-a456-426614174000",
      name: "Example",
      email: "person@example.test",
      phone: "",
      address: "",
    };
    assert.equal(validUser(user, user.id), true);
    assert.equal(validUser({ ...user, extra: "x" }, user.id), false);
    assert.equal(validUser(user, "another"), false);
  });
  it("accepts only a positive, exact ETag", () => {
    assert.equal(versionFromEtag('"user-v2"'), 2);
    assert.equal(versionFromEtag('"user-v0"'), null);
  });
});
