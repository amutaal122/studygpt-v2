"use client";

import { Loader2, PanelLeft } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AppProvider } from "@/components/AppContext";
import { StudentGate } from "@/components/StudentGate";
import { Sidebar } from "@/components/Sidebar";
import { OfflineBanner } from "@/components/Pwa";
import { TaskTray } from "@/components/TaskTray";
import { useAuth } from "@/lib/auth";
import { useHotkeys } from "@/lib/useHotkeys";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { session, loading, unreachable, retry } = useAuth();
  // null = default (open on desktop, closed on mobile, decided by CSS); true/false = the student's choice.
  const [open, setOpen] = useState<boolean | null>(null);

  useHotkeys(() => { if (open === true) setOpen(false); });

  useEffect(() => {
    if (!loading && !session && !unreachable) router.replace("/login");
  }, [loading, session, unreachable, router]);

  if (!loading && !session && unreachable) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 px-4 text-center" role="alert">
        <p>Cannot reach StudyGPT right now. You are not signed out.</p>
        <button onClick={retry} className="rounded-full bg-white px-5 py-2.5 text-sm font-medium text-black pointer-coarse:min-h-11">Try again</button>
      </div>
    );
  }

  if (loading || !session) {
    return (
      <div className="flex h-full items-center justify-center text-muted" role="status" aria-label="Loading">
        <Loader2 className="size-6 animate-spin" />
      </div>
    );
  }

  const closeOnMobile = () => {
    if (window.matchMedia("(max-width: 767px)").matches) setOpen(false);
  };

  return (
    <StudentGate key={session.user.id}>
    <AppProvider>
      <div className="flex h-full">
        {open === true && <div className="fixed inset-0 z-20 bg-black/60 md:hidden" onClick={() => setOpen(false)} aria-hidden />}
        <aside className={`print:hidden fixed inset-y-0 left-0 z-30 md:static md:z-auto ${open === true ? "" : open === false ? "hidden" : "hidden md:block"}`}>
          <Sidebar onToggle={() => setOpen(false)} onNavigate={closeOnMobile} />
        </aside>
        <main className="relative flex min-w-0 flex-1 flex-col">
          {open !== true && (
            <button onClick={() => setOpen(true)} aria-label="Open sidebar"
              className={`absolute left-3 top-3 z-10 rounded-lg p-2 text-muted hover:bg-white/10 hover:text-white pointer-coarse:left-2 pointer-coarse:top-2 pointer-coarse:p-3 ${open === null ? "md:hidden" : ""}`}>
              <PanelLeft className="size-5" />
            </button>
          )}
          <TaskTray />
          {/* The page takes the space left above the offline bar, so the bar never covers the chat box. */}
          <div className="min-h-0 flex-1">{children}</div>
          <OfflineBanner />
        </main>
      </div>
    </AppProvider>
    </StudentGate>
  );
}
