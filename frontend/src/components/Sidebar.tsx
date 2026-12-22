"use client";

import { ClipboardCheck, FileText, Layers, LogOut, MessageSquare, PanelLeft, ScrollText, SquarePen } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useApp } from "./AppContext";
import { useAuth } from "@/lib/auth";

const NAV = [
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/summaries", label: "Summaries", icon: ScrollText },
  { href: "/flashcards", label: "Flashcards", icon: Layers },
  { href: "/quiz", label: "Quizzes", icon: ClipboardCheck },
];

export function Sidebar({ onToggle, onNavigate }: { onToggle: () => void; onNavigate: () => void }) {
  const pathname = usePathname();
  const { conversations, usage } = useApp();
  const { session, signOut } = useAuth();
  const pct = usage && usage.tokens_cap > 0 ? Math.min(100, Math.round((usage.tokens_used / usage.tokens_cap) * 100)) : 0;
  const item = (active: boolean) =>
    `flex items-center gap-3 rounded-lg px-3 py-2 text-[15px] transition hover:bg-white/10 ${active ? "bg-white/10" : ""}`;

  return (
    <div className="flex h-full w-72 flex-col border-r border-line bg-black">
      <div className="flex items-center justify-between px-5 py-4">
        <Link href="/" onClick={onNavigate} className="text-2xl font-semibold tracking-tight">StudyGPT</Link>
        <button onClick={onToggle} aria-label="Close sidebar" className="rounded-lg p-2 text-muted hover:bg-white/10 hover:text-white">
          <PanelLeft className="size-5" />
        </button>
      </div>

      <nav className="space-y-1 px-3" aria-label="Main">
        <Link href="/" onClick={onNavigate} className={item(pathname === "/")}>
          <SquarePen className="size-5" /> New chat
        </Link>
        {NAV.map(({ href, label, icon: Icon }) => (
          <Link key={href} href={href} onClick={onNavigate} className={item(pathname.startsWith(href))}>
            <Icon className="size-5" /> {label}
          </Link>
        ))}
      </nav>

      <div className="mt-5 min-h-0 flex-1 overflow-y-auto px-3">
        <p className="px-3 pb-2 text-xs font-medium uppercase tracking-wide text-muted">Chats</p>
        {conversations.length === 0 ? (
          <p className="px-3 text-sm text-muted">Your chats will appear here.</p>
        ) : (
          <ul className="space-y-0.5">
            {conversations.map((c) => (
              <li key={c.id}>
                <Link href={`/c/${c.id}`} onClick={onNavigate} title={c.title}
                  className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm hover:bg-white/10 ${pathname === `/c/${c.id}` ? "bg-white/10" : ""}`}>
                  <MessageSquare className="size-4 shrink-0 text-muted" />
                  <span className="truncate">{c.title}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="border-t border-line p-4">
        {usage && (
          <div className="mb-3" title={`${usage.tokens_used.toLocaleString()} of ${usage.tokens_cap.toLocaleString()} tokens this month`}>
            <div className="mb-1 flex justify-between text-xs text-muted">
              <span className="capitalize">{usage.plan} plan</span>
              <span>{pct}% used</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
              <div className={`h-full rounded-full ${pct >= 90 ? "bg-red-400" : "bg-white/70"}`} style={{ width: `${pct}%` }} />
            </div>
          </div>
        )}
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-sm text-muted" title={session?.user.email ?? ""}>{session?.user.email}</span>
          <button onClick={signOut} aria-label="Sign out" title="Sign out" className="rounded-lg p-2 text-muted hover:bg-white/10 hover:text-white">
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
