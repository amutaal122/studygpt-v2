"use client";

import { Loader2, Mail } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { takeAfterLogin } from "@/lib/afterLogin";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { authConfigured, supabase } from "@/lib/supabase";

const RESEND_SECONDS = 60;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function friendly(message: string): string {
  const m = message.toLowerCase();
  const wait = m.match(/after (\d+) seconds?/);
  if (wait) return `An email was just sent. You can request another in ${wait[1]} seconds.`;
  if (m.includes("email rate limit")) return "The email limit is used up. Try again in about an hour.";
  if (m.includes("rate limit")) return "Too many attempts. Please wait a few minutes and try again.";
  if (m.includes("expired") || m.includes("invalid")) return "That code is wrong or has expired. Check it or request a new one.";
  return "Something went wrong. Please try again.";
}

export default function LoginPage() {
  const router = useRouter();
  const { session, loading } = useAuth();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"email" | "code">("email");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);
  const [studentsOnly, setStudentsOnly] = useState(false);
  const codeRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!loading && session) router.replace(takeAfterLogin());
  }, [loading, session, router]);

  useEffect(() => {
    let alive = true;
    api<{ students_only: boolean }>("/access").then((a) => alive && setStudentsOnly(a.students_only)).catch(() => {});
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  useEffect(() => {
    if (step === "code") codeRef.current?.focus();
  }, [step]);

  async function sendCode(e?: React.FormEvent) {
    e?.preventDefault();
    const addr = email.trim().toLowerCase();
    if (!EMAIL_RE.test(addr)) return setError("Enter a valid email address.");
    setBusy(true);
    setError(null);
    const { error } = await supabase.auth.signInWithOtp({ email: addr, options: { shouldCreateUser: true, emailRedirectTo: window.location.origin } });
    setBusy(false);
    if (error) return setError(friendly(error.message));
    setEmail(addr);
    setStep("code");
    setCode("");
    setCooldown(RESEND_SECONDS);
  }

  async function verify(e: React.FormEvent) {
    e.preventDefault();
    if (!/^\d{6,8}$/.test(code)) return setError("Enter the code from your email (digits only).");
    setBusy(true);
    setError(null);
    const { error } = await supabase.auth.verifyOtp({ email, token: code, type: "email" });
    setBusy(false);
    if (error) return setError(friendly(error.message));
    router.replace(takeAfterLogin());
  }

  return (
    <main className="flex min-h-full items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm">
        <h1 className="mb-1 text-center text-3xl font-semibold tracking-tight">StudyGPT</h1>
        <p className="mb-8 text-center text-sm text-muted">Study from your own notes, with sources you can check.</p>

        {studentsOnly && (
          <p className="mb-4 rounded-lg border border-line bg-surface p-3 text-sm">
            For students only. Use your school or university email (for example name@university.edu.pk).
          </p>
        )}

        {!authConfigured && (
          <p role="alert" className="mb-4 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-200">
            Sign-in is not configured. Set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY in .env.local.
          </p>
        )}

        {step === "email" ? (
          <form onSubmit={sendCode} className="space-y-3">
            <label htmlFor="email" className="text-sm font-medium">Email</label>
            <input
              id="email"
              type="email"
              autoComplete="email"
              autoFocus
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder={studentsOnly ? "you@university.edu.pk" : "you@example.com"}
              className="w-full rounded-xl border border-line bg-surface px-4 py-3 outline-none placeholder:text-muted focus:border-white/40"
            />
            <button
              disabled={busy || !authConfigured}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-white py-3 font-medium text-black transition hover:bg-white/90 disabled:opacity-50"
            >
              {busy ? <Loader2 className="size-4 animate-spin" /> : <Mail className="size-4" />}
              Continue with email
            </button>
            <p className="text-center text-xs text-muted">We will email you a one-time code. No password needed.</p>
          </form>
        ) : (
          <form onSubmit={verify} className="space-y-3">
            <p className="text-sm">
              We sent an email to <span className="font-medium">{email}</span>. Type the code from it, or open its sign-in link in this browser.
            </p>
            <label htmlFor="code" className="text-sm font-medium">Code</label>
            <input
              id="code"
              ref={codeRef}
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="\d*"
              maxLength={8}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              placeholder="123456"
              className="w-full rounded-xl border border-line bg-surface px-4 py-3 text-center text-2xl tracking-[0.4em] outline-none placeholder:tracking-normal placeholder:text-muted focus:border-white/40"
            />
            <button
              disabled={busy || code.length < 6}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-white py-3 font-medium text-black transition hover:bg-white/90 disabled:opacity-50"
            >
              {busy && <Loader2 className="size-4 animate-spin" />}
              Verify and sign in
            </button>
            <div className="flex items-center justify-between text-sm text-muted">
              <button type="button" onClick={() => { setStep("email"); setError(null); }} className="hover:text-white">
                Use a different email
              </button>
              <button type="button" disabled={cooldown > 0 || busy} onClick={() => sendCode()} className="hover:text-white disabled:opacity-50 disabled:hover:text-muted">
                {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend code"}
              </button>
            </div>
          </form>
        )}

        {error && (
          <p role="alert" className="mt-4 rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-200">
            {error}
          </p>
        )}
      </div>
    </main>
  );
}
