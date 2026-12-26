"use client";

import { Download, Highlighter, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { btnPrimary, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import {
  type Doc,
  type Highlight,
  api,
  deleteHighlight,
  exportHighlights,
  listHighlights,
} from "@/lib/api";

const COLOR_BORDER: Record<string, string> = {
  yellow: "border-l-yellow-400",
  green: "border-l-green-400",
  blue: "border-l-blue-400",
  pink: "border-l-pink-400",
};

const COLORS = ["yellow", "green", "blue", "pink"] as const;

export default function HighlightsPage() {
  const [highlights, setHighlights] = useState<Highlight[] | null>(null);
  const [docs, setDocs] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    Promise.all([listHighlights(), api<Doc[]>("/documents")])
      .then(([hl, ds]) => {
        if (!alive) return;
        setHighlights(hl);
        const map: Record<string, string> = {};
        for (const d of ds) map[d.id] = d.filename;
        setDocs(map);
      })
      .catch((e) => alive && (setHighlights([]), setError(errorMessage(e))));
    return () => { alive = false; };
  }, []);

  async function handleDelete(id: string) {
    try {
      await deleteHighlight(id);
      setHighlights((prev) => prev?.filter((h) => h.id !== id) ?? null);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function handleExport() {
    try {
      const { markdown } = await exportHighlights();
      const blob = new Blob([markdown], { type: "text/markdown" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "highlights.md";
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  const filtered = highlights?.filter((h) => !filter || h.color === filter) ?? [];
  const grouped = Map.groupBy
    ? Map.groupBy(filtered, (h: Highlight) => h.document_id)
    : filtered.reduce((m, h) => {
        const arr = m.get(h.document_id) ?? [];
        arr.push(h);
        m.set(h.document_id, arr);
        return m;
      }, new Map<string, Highlight[]>());

  return (
    <Page
      title="Highlights"
      action={
        highlights && highlights.length > 0 ? (
          <button onClick={handleExport} className={btnPrimary}>
            <Download className="size-4" /> Export Markdown
          </button>
        ) : undefined
      }
    >
      {error && <ErrorBox>{error}</ErrorBox>}

      {/* Color filter chips */}
      {highlights && highlights.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          <button
            onClick={() => setFilter(null)}
            className={`rounded-full px-3 py-1 text-sm transition ${!filter ? "bg-white text-black" : "bg-surface text-muted hover:text-white"}`}
          >
            All
          </button>
          {COLORS.map((c) => (
            <button
              key={c}
              onClick={() => setFilter(filter === c ? null : c)}
              className={`rounded-full px-3 py-1 text-sm capitalize transition ${filter === c ? "bg-white text-black" : "bg-surface text-muted hover:text-white"}`}
            >
              {c}
            </button>
          ))}
        </div>
      )}

      {highlights === null ? (
        <Spinner />
      ) : filtered.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line p-10 text-center text-muted">
          <Highlighter className="mx-auto mb-2 size-6" />
          {highlights.length === 0
            ? "No highlights yet. In a chat, open a source under an answer and choose Save highlight."
            : "No highlights match this filter."}
        </p>
      ) : (
        <div className="space-y-6">
          {[...grouped.entries()].map(([docId, items]) => (
            <section key={docId}>
              <h2 className="mb-2 text-sm font-semibold text-muted">
                {docs[docId] ?? "Unknown document"}
              </h2>
              <div className="space-y-2">
                {items.map((h) => (
                  <div
                    key={h.id}
                    className={`flex items-start gap-3 rounded-xl border border-line bg-surface p-4 border-l-4 ${COLOR_BORDER[h.color] ?? "border-l-yellow-400"}`}
                  >
                    <div className="min-w-0 flex-1">
                      <p className="italic">&ldquo;{h.text}&rdquo;</p>
                      {h.note && <p className="mt-1 text-sm text-muted">{h.note}</p>}
                      {h.page_or_chunk != null && (
                        <p className="mt-1 text-xs text-muted/60">Page {h.page_or_chunk}</p>
                      )}
                    </div>
                    <button
                      onClick={() => handleDelete(h.id)}
                      className="shrink-0 rounded-lg p-1.5 text-muted transition hover:bg-red-500/10 hover:text-red-500"
                      title="Delete highlight"
                    >
                      <Trash2 className="size-4" />
                    </button>
                  </div>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
    </Page>
  );
}
