"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, type Conversation, type Level, type Usage } from "@/lib/api";
import { errorMessage } from "./ui";

/** A long AI job (summary, quiz, deck, plan) that keeps running while the student does other things. */
export type BgTask = {
  id: string;
  label: string;
  status: "running" | "done" | "error";
  href?: string;
  error?: string;
};

type StartTask = <T>(opts: { label: string; run: () => Promise<T>; href: (r: T) => string }) => { id: string; done: Promise<T> };

type Ctx = {
  conversations: Conversation[];
  refreshConversations: () => void;
  usage: Usage | null;
  refreshUsage: () => void;
  level: Level | null;
  setLevel: (l: Level | null) => Promise<void>;
  tasks: BgTask[];
  startTask: StartTask;
  dismissTask: (id: string) => void;
};

const AppCtx = createContext<Ctx | null>(null);
const MAX_TASKS = 10;

/** Desktop browsers only: phone browsers need a service worker for notifications, and this app has none. */
export const canNotify = () =>
  typeof window !== "undefined" && "Notification" in window && window.matchMedia?.("(pointer: fine)").matches === true;

function notify(title: string, body: string) {
  if (typeof document === "undefined" || !document.hidden) return;
  if (!canNotify() || Notification.permission !== "granted") return;
  try { new Notification(title, { body, tag: "studygpt-task" }); } catch { /* the tray still shows it */ }
}

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [level, setLevelState] = useState<Level | null>(null);
  const [tasks, setTasks] = useState<BgTask[]>([]);
  const seq = useRef(0);

  const refreshConversations = useCallback(() => {
    api<Conversation[]>("/conversations").then(setConversations).catch(() => {});
  }, []);
  const refreshUsage = useCallback(() => {
    api<Usage>("/me/usage").then(setUsage).catch(() => {});
  }, []);

  useEffect(() => {
    refreshConversations();
    refreshUsage();
    api<{ level: Level | null }>("/me/preferences").then((p) => setLevelState(p.level)).catch(() => {});
  }, [refreshConversations, refreshUsage]);

  const setLevel = useCallback(async (l: Level | null) => {
    const prev = level;
    setLevelState(l);
    try {
      await api("/me/preferences", { method: "PUT", body: JSON.stringify({ level: l }) });
    } catch {
      setLevelState(prev); // roll back if it did not save
    }
  }, [level]);

  const patch = useCallback((id: string, p: Partial<BgTask>) => setTasks((ts) => ts.map((t) => (t.id === id ? { ...t, ...p } : t))), []);

  const startTask = useCallback<StartTask>(({ label, run, href }) => {
    const id = `t${++seq.current}`;
    // Keep the tray short: past 10 entries drop the oldest finished ones, never a job that is still running.
    setTasks((ts) => {
      const next: BgTask[] = [...ts, { id, label, status: "running" }];
      let extra = next.length - MAX_TASKS;
      return extra <= 0 ? next : next.filter((t) => !(extra > 0 && t.status !== "running" && extra-- > 0));
    });
    const done = run().then(
      (r) => {
        patch(id, { status: "done", href: href(r) });
        refreshUsage();
        notify("StudyGPT: ready", `${label} is ready.`);
        return r;
      },
      (e: unknown) => {
        patch(id, { status: "error", error: errorMessage(e) });
        notify("StudyGPT: failed", `${label} did not finish.`);
        throw e;
      },
    );
    done.catch(() => {}); // the tray shows the error; callers that await it handle it themselves
    return { id, done };
  }, [patch, refreshUsage]);

  const dismissTask = useCallback((id: string) => setTasks((ts) => ts.filter((t) => t.id !== id)), []);

  // Closing or reloading the tab stops jobs that are still running, so ask first.
  const running = tasks.some((t) => t.status === "running");
  useEffect(() => {
    if (!running) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; }; // returnValue: older Safari and Chrome
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [running]);

  return (
    <AppCtx.Provider value={{ conversations, refreshConversations, usage, refreshUsage, level, setLevel, tasks, startTask, dismissTask }}>
      {children}
    </AppCtx.Provider>
  );
}

export function useApp(): Ctx {
  const c = useContext(AppCtx);
  if (!c) throw new Error("useApp must be used inside AppProvider");
  return c;
}

/**
 * Run a long AI job in the background. While this page stays open the result comes back here
 * (and the tray entry is cleared); if the student moves on, the tray keeps it with an Open link.
 */
export function useBackgroundJob() {
  const { tasks, startTask, dismissTask } = useApp();
  const mounted = useRef(true);
  const latest = useRef<string | null>(null);
  const [latestId, setLatestId] = useState<string | null>(null);
  // Worked out from the shared task list, not kept here: Next keeps recent pages alive but hidden
  // (cacheComponents), so a page can miss the moment its job ends and must not stay stuck on "busy".
  const busy = latestId !== null && tasks.some((t) => t.id === latestId && t.status === "running");

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const run = useCallback(<T,>(opts: {
    label: string; work: () => Promise<T>; href: (r: T) => string;
    onDone: (r: T) => void; onError: (message: string) => void;
  }) => {
    const { id, done } = startTask({ label: opts.label, run: opts.work, href: opts.href });
    latest.current = id;
    setLatestId(id);
    done.then(
      (r) => {
        if (!mounted.current || latest.current !== id) return;
        dismissTask(id);
        opts.onDone(r);
      },
      (e: unknown) => {
        if (!mounted.current || latest.current !== id) return;
        dismissTask(id);
        opts.onError(errorMessage(e));
      },
    );
  }, [startTask, dismissTask]);

  return { busy, run };
}
