"use client";

import { ClipboardCheck, FileText, Layers, MessageSquare, NotebookPen, ScrollText, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ErrorBox, errorMessage, Page, Spinner, when } from "@/components/ui";
import { api } from "@/lib/api";

type Result = { type: string; id: string; title: string; snippet: string; url: string; created_at: string };

const ICONS: Record<string, typeof FileText> = {
  document: FileText, note: NotebookPen, summary: ScrollText,
  deck: Layers, chat: MessageSquare, quiz: ClipboardCheck,
};
const LABELS: Record<string, string> = {
  document: "Document", note: "Note", summary: "Summary",
  deck: "Flashcards", chat: "Chat", quiz: "Quiz",
};

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Result[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    const q = query.trim();
    if (!q) return;
    let alive = true;
    const t = setTimeout(() => {
      setLoading(true);
      api<Result[]>(`/global-search?q=${encodeURIComponent(q)}`)
        .then((r) => { if (alive) { setResults(r); setError(null); } })
        .catch((e) => alive && setError(errorMessage(e)))
        .finally(() => alive && setLoading(false));
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [query]);

  const onChange = (v: string) => {
    setQuery(v);
    if (!v.trim()) { setResults(null); setLoading(false); }
  };

  return (
    <Page title="Search">
      {error && <ErrorBox>{error}</ErrorBox>}
      <div className="relative mb-6">
        <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
        <input autoFocus dir="auto" value={query} onChange={(e) => onChange(e.target.value)}
          placeholder="Search documents, notes, summaries, flashcards, chats… (Ctrl+K)"
          className="w-full rounded-2xl border border-line bg-transparent py-3 pl-10 pr-4 text-sm outline-none focus:border-white/40" />
      </div>

      {loading && <Spinner />}

      {results !== null && !loading && (
        results.length === 0 ? (
          <p className="text-center text-sm text-muted">No results for &ldquo;{query.trim()}&rdquo;</p>
        ) : (
          <ul className="divide-y divide-line rounded-2xl border border-line">
            {results.map((r) => {
              const Icon = ICONS[r.type] ?? FileText;
              return (
                <li key={`${r.type}-${r.id}`}>
                  <Link href={r.url} className="flex items-start gap-3 px-4 py-3 hover:bg-white/5">
                    <Icon className="mt-0.5 size-4 shrink-0 text-muted" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span dir="auto" className="truncate font-medium">{r.title}</span>
                        <span className="shrink-0 text-xs text-muted">{LABELS[r.type] ?? r.type} · {when(r.created_at)}</span>
                      </div>
                      {r.snippet && <p dir="auto" className="mt-0.5 truncate text-sm text-muted">{r.snippet}</p>}
                    </div>
                  </Link>
                </li>
              );
            })}
          </ul>
        )
      )}

      {results === null && !loading && (
        <p className="text-center text-sm text-muted">Type to search across all your content.</p>
      )}
    </Page>
  );
}
