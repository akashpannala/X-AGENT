import assert from "node:assert/strict";
import test from "node:test";

import { signInWithSupabase } from "../src/auth.ts";

test("rejects when Supabase is not configured", async () => {
  await assert.rejects(
    signInWithSupabase(null, "user@example.com", "password"),
    /Supabase Auth is not configured/,
  );
});

test("returns access token from Supabase sign in", async () => {
  const client = {
    auth: {
      async signInWithPassword({ email, password }) {
        assert.equal(email, "user@example.com");
        assert.equal(password, "password");
        return {
          data: { session: { access_token: "token-123" } },
          error: null,
        };
      },
    },
  };
  assert.equal(
    await signInWithSupabase(client, "user@example.com", "password"),
    "token-123",
  );
});

test("surfaces Supabase auth errors", async () => {
  const client = {
    auth: {
      async signInWithPassword() {
        return { data: { session: null }, error: { message: "bad login" } };
      },
    },
  };
  await assert.rejects(
    signInWithSupabase(client, "user@example.com", "wrong"),
    /bad login/,
  );
});
