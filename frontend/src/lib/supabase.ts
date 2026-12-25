import { AuthClient } from "@supabase/auth-js";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

export const authConfigured = Boolean(url && key);

const base = (url ?? "http://localhost:54321").replace(/\/+$/, "");
const apikey = key ?? "missing-key";

// Only the sign-in part of Supabase is used, so only that part is downloaded (the full client also carries database,
// storage and realtime code). Browser-safe publishable key only. The session and its auto-refresh live in this client.
const auth = new AuthClient({
  url: `${base}/auth/v1`,
  headers: { apikey, Authorization: `Bearer ${apikey}` },
  storageKey: `sb-${new URL(base).hostname.split(".")[0]}-auth-token`, // the full client's name: nobody is signed out
  persistSession: true,
  autoRefreshToken: true,
  // The emailed link signs in too. PKCE: it only works in the browser that asked for it, so a link someone else made
  // cannot sign a student into the wrong account. The emailed code works on any device.
  flowType: "pkce",
  detectSessionInUrl: true,
});

export const supabase = { auth };
