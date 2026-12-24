"use client";

import { Bell, CheckCircle2, ChevronDown, Loader2, X, XCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { canNotify } from "@/lib/pwa";
import { useApp } from "./AppContext";

const subscribe = () => () => {};
const canAsk = () => canNotify() && Notification.permission === "default";

/** Background AI jobs: what is still working and what is ready to open. Hidden when there is nothing to show. */
export function TaskTray() {
  const { tasks, dismissTask } = useApp();
  const [manual, setManual] = useState(false);
  const [seen, setSeen] = useState<ReadonlySet<string>>(() => new Set());
  const [asked, setAsked] = useState(false);
  const ask = useSyncExternalStore(subscribe, canAsk, () => false) && !asked;
  const ref = useRef<HTMLDivElement>(null);
  const running = tasks.filter((t) => t.status === "running").length;
  const ready = tasks.filter((t) => t.status === "done").length;
  const failed = tasks.filter((t) => t.status === "error").length;
  const summary = [running && `${running} working`, ready && `${ready} ready`, failed && `${failed} failed`].filter(Boolean).join(" · ");
  // The list opens by itself when a job finishes, so the student sees it is ready.
  const open = manual || tasks.some((t) => t.status !== "running" && !seen.has(t.id));

  useEffect(() => {
    if (!open) return;
    const hide = () => { setManual(false); setSeen(new Set(tasks.filter((t) => t.status !== "running").map((t) => t.id))); };
    const close = (e: PointerEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) hide(); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") hide(); };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", esc); };
  }, [open, tasks]);

  if (tasks.length === 0) return null;

  const setOpen = (v: boolean) => {
    setManual(v);
    if (!v) setSeen(new Set(tasks.filter((t) => t.status !== "running").map((t) => t.id)));
  };

  return (
    <div ref={ref} className="absolute left-14 top-3 z-20 print:hidden pointer-coarse:top-2">
      <button onClick={() => setOpen(!open)} aria-expanded={open} aria-controls="task-tray"
        className="inline-flex min-h-9 items-center gap-2 rounded-full border border-line bg-surface px-3 text-sm shadow-lg hover:bg-surface-2 pointer-coarse:min-h-11">
        {running > 0 ? <Loader2 className="size-4 animate-spin" /> : ready > 0 ? <CheckCircle2 className="size-4 text-emerald-400" /> : <XCircle className="size-4 text-red-400" />}
        <span role="status">{summary}</span>
        <ChevronDown className={`size-4 text-muted transition ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <div id="task-tray" className="absolute left-0 mt-2 w-80 max-w-[calc(100vw-4.5rem)] rounded-2xl border border-line bg-surface p-2 text-sm shadow-xl">
          <p className="px-2 pb-1 pt-1 text-xs text-muted">Keep studying. These finish in the background.</p>
          <ul className="space-y-1">
            {tasks.slice().reverse().map((t) => (
              <li key={t.id} className="flex items-center gap-2 rounded-xl px-2 py-2 hover:bg-white/5">
                {t.status === "running" ? <Loader2 className="size-4 shrink-0 animate-spin text-muted" />
                  : t.status === "done" ? <CheckCircle2 className="size-4 shrink-0 text-emerald-400" />
                  : <XCircle className="size-4 shrink-0 text-red-400" />}
                <div className="min-w-0 flex-1">
                  <p dir="auto" className="truncate">{t.label}</p>
                  <p className="truncate text-xs text-muted">{t.status === "running" ? "Working…" : t.status === "done" ? "Ready" : t.error}</p>
                </div>
                {t.status === "done" && t.href && (
                  <Link href={t.href} onClick={() => { dismissTask(t.id); setOpen(false); }}
                    className="inline-flex shrink-0 items-center rounded-full bg-white px-3 py-1 text-xs font-medium text-black hover:bg-white/90 pointer-coarse:min-h-11 pointer-coarse:px-4">Open</Link>
                )}
                {t.status !== "running" && (
                  <button onClick={() => dismissTask(t.id)} aria-label={`Dismiss ${t.label}`}
                    className="shrink-0 rounded-full p-1 text-muted hover:bg-white/10 hover:text-white pointer-coarse:p-3.5"><X className="size-4" /></button>
                )}
              </li>
            ))}
          </ul>
          {running > 0 && ask && (
            <button onClick={() => { setAsked(true); void Notification.requestPermission(); }}
              className="mt-1 flex w-full items-center gap-2 rounded-xl px-2 py-2 text-left text-xs text-muted hover:bg-white/5 hover:text-white pointer-coarse:min-h-11">
              <Bell className="size-3.5" /> Notify me when it is ready, even in another tab
            </button>
          )}
        </div>
      )}
    </div>
  );
}
