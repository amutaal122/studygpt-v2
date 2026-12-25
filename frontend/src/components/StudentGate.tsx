"use client";

import { GraduationCap, Loader2, LogOut } from "lucide-react";
import { useEffect, useState } from "react";
import { YourData } from "@/components/YourData";
import { btnPrimary, card } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type Access = { students_only: boolean; is_student: boolean; allowed: boolean };

/**
 * Shows the app to students and a clear explanation to everyone else. The server enforces the rule on every
 * request; this only decides what to draw. If the check itself fails (offline), the app opens as usual.
 */
export function StudentGate({ children }: { children: React.ReactNode }) {
  const { session, signOut } = useAuth();
  const [state, setState] = useState<"checking" | "allowed" | "blocked">("checking");

  useEffect(() => {
    let alive = true;
    api<Access>("/me/access")
      .then((a) => alive && setState(a.allowed ? "allowed" : "blocked"))
      .catch(() => alive && setState("allowed"));
    return () => { alive = false; };
  }, []);

  if (state === "checking") {
    return (
      <div className="flex h-full items-center justify-center text-muted" role="status" aria-label="Loading">
        <Loader2 className="size-6 animate-spin" />
      </div>
    );
  }
  if (state === "allowed") return <>{children}</>;

  return (
    <main className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-xl px-4 py-16">
        <section className={card}>
          <h1 className="mb-2 flex items-center gap-2 text-xl font-medium"><GraduationCap className="size-5" /> StudyGPT is for students only</h1>
          <p className="text-sm text-muted">
            You are signed in as <span dir="ltr" className="break-all text-white">{session?.user.email ?? "an account with no email"}</span>,
            which is not a school or university address.
          </p>
          <p className="mt-3 text-sm text-muted">
            Sign out, then sign in with the email your school gave you (for example name@university.edu.pk). If your school
            does not give students an email, ask the person who runs this site to add your address.
          </p>
          <button onClick={() => void signOut()} className={`${btnPrimary} mt-5`}><LogOut className="size-4" /> Use a different email</button>
        </section>
        <YourData />
      </div>
    </main>
  );
}
