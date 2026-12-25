"use client";

import { BookMarked, ChevronDown, ChevronUp, ExternalLink, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { ErrorBox, errorMessage, Page, Spinner, when } from "@/components/ui";
import { api, listLibrarySources, type LibraryHealth, searchLibrary, type LibraryHit, type LibrarySourceItem } from "@/lib/api";

export default function LibraryPage() {
  const [sources, setSources] = useState<LibrarySourceItem[] | null>(null);
  const [health, setHealth] = useState<LibraryHealth | null>(null);
  const [query, setQuery] = useState("");
  const [subject, setSubject] = useState<string | null>(null);
  const [hits, setHits] = useState<LibraryHit[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSources, setShowSources] = useState(false);

  useEffect(() => {
    let alive = true;
    listLibrarySources().then((r) => alive && setSources(r)).catch((e) => alive && setError(errorMessage(e)));
    api<LibraryHealth>("/library/health").then((r) => alive && setHealth(r)).catch(() => {}); // extra detail only
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) return; // the server needs two characters
    let alive = true;
    const t = setTimeout(() => {
      setLoading(true);
      searchLibrary(q, subject)
        .then((r) => { if (alive) { setHits(r); setError(null); } })
        .catch((e) => alive && setError(errorMessage(e)))
        .finally(() => alive && setLoading(false));
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [query, subject]);

  const subjects = useMemo(() => [...new Set((sources ?? []).map((s) => s.subject))].sort(), [sources]);
  const q = query.trim();

  return (
    <Page title="Library">
      <p className="mb-4 text-sm text-muted">
        A shared library of open-licensed reference articles, refreshed daily. Every result links to its source and shows its license.
      </p>
      {error && <ErrorBox>{error}</ErrorBox>}

      <div className="relative mb-4">
        <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
        <input dir="auto" value={query} onChange={(e) => { setQuery(e.target.value); setError(null); if (e.target.value.trim().length < 2) { setHits(null); setLoading(false); } }}
          placeholder="Search the library…"
          className="w-full rounded-2xl border border-line bg-transparent py-3 pl-10 pr-4 text-sm outline-none focus:border-white/40" />
      </div>

      {subjects.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          {[null, ...subjects].map((s) => (
            <button key={s ?? "all"} onClick={() => setSubject(s)}
              className={`rounded-full px-3 py-1 text-xs transition pointer-coarse:min-h-11 ${subject === s ? "bg-white/15 text-white" : "bg-white/5 text-muted hover:bg-white/10"}`}>
              {s ?? "All subjects"}
            </button>
          ))}
        </div>
      )}

      {loading && <Spinner />}

      {hits !== null && !loading && q && (
        hits.length === 0 ? (
          <p className="mb-6 text-center text-sm text-muted">No results for &ldquo;{q}&rdquo;{subject ? ` in ${subject}` : ""}.</p>
        ) : (
          <ul className="mb-6 divide-y divide-line rounded-2xl border border-line">
            {hits.map((h, i) => (
              <li key={`${h.source_slug}-${i}`} className="px-4 py-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p dir="auto" className="truncate font-medium">{h.title}</p>
                    {h.heading && <p dir="auto" className="truncate text-xs text-muted">{h.heading}</p>}
                  </div>
                  <a href={h.url} target="_blank" rel="noopener noreferrer" aria-label={`Open ${h.title}`}
                    className="shrink-0 rounded-full p-1.5 text-muted hover:bg-white/10 hover:text-white pointer-coarse:p-3">
                    <ExternalLink className="size-4" />
                  </a>
                </div>
                <p dir="auto" className="mt-1 line-clamp-3 text-sm text-muted">{h.snippet}</p>
                <p className="mt-1 text-xs text-muted">{h.license} · {h.attribution}</p>
              </li>
            ))}
          </ul>
        )
      )}

      {!q && !loading && (
        <p className="mb-6 flex items-center justify-center gap-2 text-center text-sm text-muted">
          <BookMarked className="size-4" /> Type to search across the library.
        </p>
      )}

      <section className="rounded-2xl border border-line">
        <button onClick={() => setShowSources((v) => !v)} aria-expanded={showSources}
          className="flex w-full items-center justify-between px-4 py-3 text-left text-sm pointer-coarse:min-h-11">
          <span>Sources{sources ? ` (${sources.length})` : ""}</span>
          {showSources ? <ChevronUp className="size-4 text-muted" /> : <ChevronDown className="size-4 text-muted" />}
        </button>
        {showSources && health && (
          <p className="px-4 pb-3 text-xs text-muted">
            {health.ready} of {health.total} ready{health.last_updated ? `, last checked ${when(health.last_updated)}` : ""}.
            {health.problems.length > 0 && ` ${health.problems.length} could not be refreshed: ${health.problems.slice(0, 3).map((p) => p.title + (p.serving_older_copy ? " (showing the last good copy)" : "")).join(", ")}${health.problems.length > 3 ? " and others" : ""}.`}
          </p>
        )}
        {showSources && (
          sources === null ? <div className="px-4 pb-4"><Spinner /></div> :
          sources.length === 0 ? <p className="px-4 pb-4 text-sm text-muted">No sources have been added yet.</p> : (
            <ul className="divide-y divide-line border-t border-line">
              {sources.map((s) => (
                <li key={s.slug} className="px-4 py-3 text-sm">
                  <div className="flex items-center justify-between gap-3">
                    <a href={s.url} target="_blank" rel="noopener noreferrer" dir="auto" className="min-w-0 truncate hover:underline">{s.title}</a>
                    <span className="shrink-0 text-xs text-muted">{s.fetched_at ? `Updated ${when(s.fetched_at)}` : "Not fetched yet"}</span>
                  </div>
                  <p className="text-xs text-muted">
                    {s.subject} · <a href={s.license_url} target="_blank" rel="noopener noreferrer" className="underline">{s.license}</a> · {s.attribution}
                  </p>
                </li>
              ))}
            </ul>
          )
        )}
      </section>
    </Page>
  );
}
