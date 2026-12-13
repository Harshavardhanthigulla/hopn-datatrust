import assert from "node:assert/strict";
import { test } from "node:test";
import { inviteLink, inviteToken } from "../lib/invite.ts";

test("a link carries the token after the hash and it is read back", () => {
  const token = "Ab3_-".repeat(9);
  const link = new URL(inviteLink("https://example.com", token));
  assert.equal(link.pathname, "/invite/");
  assert.equal(link.search, "");
  assert.equal(inviteToken(link.hash), token);
});

test("anything that cannot be a token is ignored", () => {
  for (const hash of ["", "#", "#main", "#" + "a".repeat(101), "#<script>alert(1)</script>"]) assert.equal(inviteToken(hash), null, hash);
});
