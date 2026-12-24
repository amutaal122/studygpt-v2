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

function notify(title: string, body: string) {
  if (typeof document === "undefined" || !document.hidden) return;
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  try { new Notification(title, { body, tag: "studygpt-task" }); } catch { /* some browsers only allow it from a service worker */ }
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
    setTasks((ts) => [...ts.slice(-9), { id, label, status: "running" }]); // keep the tray short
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
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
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
  const { startTask, dismissTask } = useApp();
  const mounted = useRef(true);
  const latest = useRef<string | null>(null);
  const [busy, setBusy] = useState(false);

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
    setBusy(true);
    done.then(
      (r) => {
        if (!mounted.current || latest.current !== id) return;
        dismissTask(id);
        setBusy(false);
        opts.onDone(r);
      },
      (e: unknown) => {
        if (!mounted.current || latest.current !== id) return;
        dismissTask(id);
        setBusy(false);
        opts.onError(errorMessage(e));
      },
    );
  }, [startTask, dismissTask]);

  return { busy, run };
}
