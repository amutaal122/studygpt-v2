"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, type Conversation, type Level, type Usage } from "@/lib/api";

type Ctx = {
  conversations: Conversation[];
  refreshConversations: () => void;
  usage: Usage | null;
  refreshUsage: () => void;
  level: Level | null;
  setLevel: (l: Level | null) => Promise<void>;
};

const AppCtx = createContext<Ctx | null>(null);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [level, setLevelState] = useState<Level | null>(null);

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

  return (
    <AppCtx.Provider value={{ conversations, refreshConversations, usage, refreshUsage, level, setLevel }}>
      {children}
    </AppCtx.Provider>
  );
}

export function useApp(): Ctx {
  const c = useContext(AppCtx);
  if (!c) throw new Error("useApp must be used inside AppProvider");
  return c;
}
