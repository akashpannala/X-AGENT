import type { SupabaseClient } from "@supabase/supabase-js";

export async function signInWithSupabase(
  client: SupabaseClient | null,
  email: string,
  password: string,
): Promise<string> {
  if (!client) {
    throw new Error("Supabase Auth is not configured.");
  }
  const { data, error } = await client.auth.signInWithPassword({
    email,
    password,
  });
  if (error || !data.session) {
    throw new Error(error?.message ?? "Supabase sign in failed.");
  }
  return data.session.access_token;
}
