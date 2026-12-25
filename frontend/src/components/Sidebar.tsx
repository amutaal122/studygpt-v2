"use client";

import { BarChart3, BookMarked, CalendarCheck, ClipboardCheck, Compass, FileText, Highlighter, KeyRound, Layers, LogOut, MessageSquare, NotebookPen, PanelLeft, Search, Timer, TrendingUp, Pencil, ScrollText, SquarePen, Trash2 } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { useApp } from "./AppContext";
import { InstallButton } from "./Pwa";
import { useAuth } from "@/lib/auth";
import { api, ApiError, type Conversation } from "@/lib/api";

const NAV = [
  { href: "/coach", label: "Coach", icon: Compass },
  { href: "/search", label: "Search", icon: Search },
  { href: "/progress", label: "Progress", icon: TrendingUp },
  { href: "/stats", label: "Study stats", icon: BarChart3 },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/library", label: "Library", icon: BookMarked },
  { href: "/highlights", label: "Highlights", icon: Highlighter },
  { href: "/plans", label: "Study plans", icon: CalendarCheck },
  { href: "/focus", label: "Focus timer", icon: Timer },
  { href: "/notes", label: "Notes", icon: NotebookPen },
  { href: "/summaries", label: "Summaries", icon: ScrollText },
  { href: "/flashcards", label: "Flashcards", icon: Layers },
  { href: "/quiz", label: "Quizzes", icon: ClipboardCheck },
];

const RECENT = 5; // chats shown before "Show all"

function ChatRow({ c, active, onNavigate }: { c: Conversation; active: boolean; onNavigate: () => void }) {
  const { refreshConversations } = useApp();
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(c.title);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    const next = title.trim();
    setEditing(false);
    if (!next || next === c.title) { setTitle(c.title); return; }
    try {
      await api(`/conversations/${c.id}`, { method: "PATCH", body: JSON.stringify({ title: next }) });
      refreshConversations();
    } catch (e) {
      setTitle(c.title);
      setError(e instanceof ApiError ? e.message : "Could not rename the chat.");
    }
  };

  const del = async () => {
    if (!window.confirm(`Delete "${c.title}"? This cannot be undone.`)) return;
    try {
      await api(`/conversations/${c.id}`, { method: "DELETE" });
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) {
        setError(e instanceof ApiError ? e.message : "Could not delete the chat.");
        return;
      }
    }
    refreshConversations();
    if (active) router.push("/");
  };

  const btn = "inline-flex items-center justify-center rounded p-1 text-muted hover:bg-white/10 hover:text-white pointer-coarse:min-h-11 pointer-coarse:min-w-11";
  return (
    <li className="group relative">
      {editing ? (
        <input autoFocus value={title} maxLength={200} aria-label="Chat title"
          onChange={(e) => setTitle(e.target.value)} onBlur={save}
          onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { setTitle(c.title); setEditing(false); } }}
          className="w-full rounded-lg border border-line bg-black px-3 py-2 text-sm outline-none focus:border-white/40" />
      ) : (
        <>
          <Link href={`/c/${c.id}`} onClick={onNavigate} title={c.title}
            className={`flex items-center gap-2 rounded-lg px-3 py-2 pr-16 text-sm hover:bg-white/10 pointer-coarse:min-h-11 pointer-coarse:pr-24 ${active ? "bg-white/10" : ""}`}>
            <MessageSquare className="size-4 shrink-0 text-muted" />
            <span className="truncate">{c.title}</span>
          </Link>
          {/* Hover shows these with a mouse; touch screens have no hover, so they always show there. */}
          <div className="absolute right-1.5 top-1/2 flex -translate-y-1/2 gap-0.5 opacity-0 focus-within:opacity-100 group-hover:opacity-100 pointer-coarse:opacity-100">
            <button aria-label={`Rename ${c.title}`} title="Rename" className={btn} onClick={() => { setError(null); setEditing(true); }}><Pencil className="size-3.5" /></button>
            <button aria-label={`Delete ${c.title}`} title="Delete" className={`${btn} hover:text-red-300`} onClick={del}><Trash2 className="size-3.5" /></button>
          </div>
        </>
      )}
      {error && <p role="alert" className="px-3 pb-1 text-xs text-red-300">{error}</p>}
    </li>
  );
}

export function Sidebar({ onToggle, onNavigate }: { onToggle: () => void; onNavigate: () => void }) {
  const pathname = usePathname();
  const { conversations, usage } = useApp();
  const { session, signOut } = useAuth();
  const [allChats, setAllChats] = useState(false);
  // Newest first from the server. The open chat stays listed even when it is an older one.
  const shown = allChats ? conversations : conversations.filter((c, i) => i < RECENT || pathname === `/c/${c.id}`);
  const pct = usage && usage.tokens_cap > 0 ? Math.min(100, Math.round((usage.tokens_used / usage.tokens_cap) * 100)) : 0;
  const item = (active: boolean) =>
    `flex items-center gap-3 rounded-lg px-3 py-2 text-[15px] transition hover:bg-white/10 pointer-coarse:min-h-11 ${active ? "bg-white/10" : ""}`;

  return (
    <div className="flex h-full w-72 flex-col border-r border-line bg-black">
      <div className="flex items-center justify-between px-5 py-4">
        <Link href="/" onClick={onNavigate} className="flex items-center gap-2 text-2xl font-semibold tracking-tight pointer-coarse:min-h-11">
          <Image src="/logo-mark.png" alt="" width={32} height={32} unoptimized /> StudyGPT
        </Link>
        <button onClick={onToggle} aria-label="Close sidebar" className="rounded-lg p-2 text-muted hover:bg-white/10 hover:text-white pointer-coarse:p-3">
          <PanelLeft className="size-5" />
        </button>
      </div>

      {/* One scrolling column, so a short screen never squeezes the recent chats out of sight. */}
      <div className="min-h-0 flex-1 overflow-y-auto px-3">
        <Link href="/" onClick={onNavigate} className={item(pathname === "/")}>
          <SquarePen className="size-5" /> New chat
        </Link>

        <section aria-labelledby="recent-chats" className="mb-4 mt-3">
          <h2 id="recent-chats" className="px-3 pb-2 text-xs font-medium uppercase tracking-wide text-muted">Recent chats</h2>
          {conversations.length === 0 ? (
            <p className="px-3 text-sm text-muted">Your chats will appear here.</p>
          ) : (
            <ul className="space-y-0.5">
              {shown.map((c) => (
                <ChatRow key={c.id} c={c} active={pathname === `/c/${c.id}`} onNavigate={onNavigate} />
              ))}
            </ul>
          )}
          {conversations.length > RECENT && (
            <button onClick={() => setAllChats((v) => !v)} aria-expanded={allChats}
              className="mt-1 w-full rounded-lg px-3 py-1.5 text-left text-sm text-muted hover:bg-white/10 hover:text-white pointer-coarse:min-h-11">
              {allChats ? "Show fewer" : `Show all (${conversations.length})`}
            </button>
          )}
        </section>

        <nav className="space-y-1 border-t border-line pb-3 pt-3" aria-label="Main">
          {NAV.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} onClick={onNavigate} className={item(pathname.startsWith(href))}>
              <Icon className="size-5" /> {label}
            </Link>
          ))}
        </nav>
      </div>

      <div className="px-3 pb-2"><InstallButton /></div>

      <div className="border-t border-line p-4">
        {usage && (
          <div className="mb-3" title={`${usage.tokens_used.toLocaleString()} of ${usage.tokens_cap.toLocaleString()} tokens this month`}>
            <div className="mb-1 flex justify-between text-xs text-muted">
              <span className="capitalize">{usage.plan} plan</span>
              <span>{usage.own_keys?.length ? "Own key" : `${pct}% used`}</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
              <div className={`h-full rounded-full ${pct >= 90 ? "bg-red-400" : "bg-white/70"}`} style={{ width: `${pct}%` }} />
            </div>
          </div>
        )}
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-sm text-muted" title={session?.user.email ?? ""}>{session?.user.email}</span>
          <Link href="/settings" aria-label="Settings" title="Settings: your own API keys" className="ml-auto rounded-lg p-2 text-muted hover:bg-white/10 hover:text-white pointer-coarse:p-3.5">
            <KeyRound className="size-4" />
          </Link>
          <button onClick={signOut} aria-label="Sign out" title="Sign out" className="rounded-lg p-2 text-muted hover:bg-white/10 hover:text-white pointer-coarse:p-3.5">
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
