"use client";

import { ClipboardCheck, FileText, Layers, MessageSquare, NotebookPen, ScrollText, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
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
const ALL_TYPES = Object.keys(LABELS);

function Highlight({ text, query }: { text: string; query: string }) {
  if (!query) return <>{text}</>;
  const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const parts = text.split(new RegExp(`(${escaped})`, "gi"));
  return (
    <>
      {parts.map((p, i) =>
        p.toLowerCase() === query.toLowerCase()
          ? <mark key={i} className="bg-yellow-400/30 text-inherit rounded-sm px-0.5">{p}</mark>
          : p
      )}
    </>
  );
}

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Result[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [typeFilter, setTypeFilter] = useState<string | null>(null);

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

  const filtered = useMemo(() => {
    if (!results) return null;
    if (!typeFilter) return results;
    return results.filter((r) => r.type === typeFilter);
  }, [results, typeFilter]);

  const typeCounts = useMemo(() => {
    if (!results) return {};
    const counts: Record<string, number> = {};
    for (const r of results) counts[r.type] = (counts[r.type] ?? 0) + 1;
    return counts;
  }, [results]);

  const q = query.trim();

  return (
    <Page title="Search">
      {error && <ErrorBox>{error}</ErrorBox>}
      <div className="relative mb-4">
        <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
        <input autoFocus dir="auto" value={query} onChange={(e) => onChange(e.target.value)}
          placeholder="Search documents, notes, summaries, flashcards, chats, quizzes… (Ctrl+K)"
          className="w-full rounded-2xl border border-line bg-transparent py-3 pl-10 pr-4 text-sm outline-none focus:border-white/40" />
      </div>

      {results && results.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          <button onClick={() => setTypeFilter(null)}
            className={`rounded-full px-3 py-1 text-xs transition ${!typeFilter ? "bg-white/15 text-white" : "bg-white/5 text-muted hover:bg-white/10"}`}>
            All ({results.length})
          </button>
          {ALL_TYPES.filter((t) => typeCounts[t]).map((t) => (
            <button key={t} onClick={() => setTypeFilter(typeFilter === t ? null : t)}
              className={`rounded-full px-3 py-1 text-xs transition ${typeFilter === t ? "bg-white/15 text-white" : "bg-white/5 text-muted hover:bg-white/10"}`}>
              {LABELS[t]} ({typeCounts[t]})
            </button>
          ))}
        </div>
      )}

      {loading && <Spinner />}

      {filtered !== null && !loading && (
        filtered.length === 0 ? (
          <p className="text-center text-sm text-muted">No results for &ldquo;{q}&rdquo;{typeFilter ? ` in ${LABELS[typeFilter]}` : ""}</p>
        ) : (
          <ul className="divide-y divide-line rounded-2xl border border-line">
            {filtered.map((r) => {
              const Icon = ICONS[r.type] ?? FileText;
              return (
                <li key={`${r.type}-${r.id}`}>
                  <Link href={r.url} className="flex items-start gap-3 px-4 py-3 hover:bg-white/5">
                    <Icon className="mt-0.5 size-4 shrink-0 text-muted" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span dir="auto" className="truncate font-medium"><Highlight text={r.title} query={q} /></span>
                        <span className="shrink-0 text-xs text-muted">{LABELS[r.type] ?? r.type} · {when(r.created_at)}</span>
                      </div>
                      {r.snippet && <p dir="auto" className="mt-0.5 line-clamp-2 text-sm text-muted"><Highlight text={r.snippet} query={q} /></p>}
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
