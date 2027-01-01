"use client";

import { Loader2, Mail } from "lucide-react";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { takeAfterLogin } from "@/lib/afterLogin";
import { api, ApiError } from "@/lib/api";
import { type Session, useAuth } from "@/lib/auth";

const RESEND_SECONDS = 60;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function friendly(e: unknown): string {
  if (e instanceof ApiError && e.status !== 422) return e.message; // the server's messages are written for students
  return "Something went wrong. Please try again.";
}

export default function LoginPage() {
  const router = useRouter();
  const { session, loading, signedIn } = useAuth();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"email" | "code">("email");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);
  const [studentsOnly, setStudentsOnly] = useState(false);
  const codeRef = useRef<HTMLInputElement>(null);
  const linkUsed = useRef(false); // a link works once

  // Coming back from the emailed link: ?code=... on success, #error=... otherwise.
  useEffect(() => {
    if (linkUsed.current) return;
    const linkCode = new URLSearchParams(window.location.search).get("code");
    const failed = window.location.hash.includes("error=");
    if (!linkCode && !failed) return;
    linkUsed.current = true;
    window.history.replaceState(null, "", window.location.pathname);
    (async () => {
      if (!linkCode) return setError("That link has expired or was already used. Request a new one.");
      setBusy(true);
      try {
        await api("/auth/link/verify", { method: "POST", body: JSON.stringify({ code: linkCode }) });
        const { user } = await api<{ user: Session["user"] | null }>("/auth/session");
        if (user) signedIn({ user });
        else setError("Your browser did not keep the sign-in. Allow cookies and request a new link.");
      } catch (err) {
        setError(friendly(err));
      } finally {
        setBusy(false);
      }
    })();
  }, [signedIn]);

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
    try {
      await api("/auth/otp/request", { method: "POST", body: JSON.stringify({ email: addr }) });
      setEmail(addr);
      setStep("code");
      setCode("");
      setCooldown(RESEND_SECONDS);
    } catch (err) {
      setError(friendly(err));
    } finally {
      setBusy(false);
    }
  }

  async function verify(e: React.FormEvent) {
    e.preventDefault();
    if (!/^\d{6}$/.test(code)) return setError("Enter the 6-digit code from your email.");
    setBusy(true);
    setError(null);
    try {
      await api("/auth/otp/verify", { method: "POST", body: JSON.stringify({ email, code }) });
      // Ask again: if the browser refused the cookie, say so instead of bouncing back to this page for ever.
      const { user } = await api<{ user: Session["user"] | null }>("/auth/session");
      if (user) signedIn({ user });
      else setError("Your browser did not keep the sign-in. Allow cookies, and in development open the app at http://localhost:3000.");
    } catch (err) {
      setError(friendly(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-full items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm">
        <h1 className="mb-3 flex justify-center"><Image src="/logo.png" alt="StudyGPT" width={160} height={160} priority unoptimized /></h1>
        <p className="mb-8 text-center text-sm text-muted">Study from your own notes, with sources you can check.</p>

        {studentsOnly && (
          <p className="mb-4 rounded-lg border border-line bg-surface p-3 text-sm">
            For students only. Use your school or university email (for example name@university.edu.pk).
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
              disabled={busy}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-white py-3 font-medium text-black transition hover:bg-white/90 disabled:opacity-50"
            >
              {busy ? <Loader2 className="size-4 animate-spin" /> : <Mail className="size-4" />}
              Continue with email
            </button>
            <p className="text-center text-xs text-muted">We will email you a sign-in link or code. No password needed.</p>
          </form>
        ) : (
          <form onSubmit={verify} className="space-y-3">
            <p className="text-sm">
              We sent an email to <span className="font-medium">{email}</span>. Open its sign-in link in this browser, or type the 6-digit code if it has one.
            </p>
            <label htmlFor="code" className="text-sm font-medium">Code</label>
            <input
              id="code"
              ref={codeRef}
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="\d*"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              placeholder="123456"
              className="w-full rounded-xl border border-line bg-surface px-4 py-3 text-center text-2xl tracking-[0.4em] outline-none placeholder:tracking-normal placeholder:text-muted focus:border-white/40"
            />
            <button
              disabled={busy || code.length !== 6}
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
