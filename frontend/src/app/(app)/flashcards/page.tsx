"use client";

import { Layers, Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useBackgroundJob } from "@/components/AppContext";
import { BackgroundHint, btnGhost, btnPrimary, card, DocPicker, ErrorBox, errorMessage, Field, LEVEL_OPTIONS, Page, Select, Spinner } from "@/components/ui";
import { api, type DeckListItem, type FlashStats, type Level } from "@/lib/api";

export default function FlashcardsPage() {
  const router = useRouter();
  const { busy, run } = useBackgroundJob();
  const [decks, setDecks] = useState<DeckListItem[] | null>(null);
  const [stats, setStats] = useState<FlashStats | null>(null);
  const [docs, setDocs] = useState<string[]>([]);
  const [n, setN] = useState(10);
  const [level, setLevel] = useState<Level | "">("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<DeckListItem[]>("/flashcards/decks").then((r) => alive && setDecks(r)).catch((e) => alive && (setDecks([]), setError(errorMessage(e))));
    api<FlashStats>("/flashcards/stats").then((r) => alive && setStats(r)).catch(() => {});
    return () => { alive = false; };
  }, []);

  function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    run({
      label: `${n} flashcards`,
      work: () => api<{ id: string }>("/flashcards/decks", {
        method: "POST",
        body: JSON.stringify({ n_cards: n, document_ids: docs.length ? docs : null, level: level || null }),
      }),
      href: (d) => `/flashcards/${d.id}`,
      onDone: (d) => router.push(`/flashcards/${d.id}`),
      onError: setError,
    });
  }

  return (
    <Page title="Flashcards" action={stats && stats.due > 0 ? <Link href="/flashcards/study" className={btnPrimary}>Study {stats.due} due</Link> : undefined}>
      {error && <ErrorBox>{error}</ErrorBox>}
      {stats && stats.cards > 0 && (
        <dl className="mb-8 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[["Due now", stats.due], ["New", stats.new], ["Reviewed today", stats.reviewed_today],
            ["Retention (30d)", stats.retention_30d === null ? "–" : `${Math.round(stats.retention_30d * 100)}%`]].map(([k, v]) => (
            <div key={k} className={card}><dt className="text-xs text-muted">{k}</dt><dd className="text-2xl font-semibold">{v}</dd></div>
          ))}
        </dl>
      )}

      <form onSubmit={create} className={`${card} mb-8 space-y-4`}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Number of cards (1-40)">
            <input type="number" min={1} max={40} value={n} onChange={(e) => setN(Math.max(1, Math.min(40, Number(e.target.value) || 1)))}
              className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40" />
          </Field>
          <Field label="Level"><Select value={level} onChange={setLevel} options={LEVEL_OPTIONS} /></Field>
        </div>
        <DocPicker value={docs} onChange={setDocs} />
        <button disabled={busy} className={btnPrimary}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : <Layers className="size-4" />}
          {busy ? "Making cards…" : "Make flashcards"}
        </button>
        {busy && <p className="text-xs text-muted"><BackgroundHint /></p>}
      </form>

      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Your decks</h2>
      {decks === null ? <Spinner /> : decks.length === 0 ? <p className="text-sm text-muted">No decks yet.</p> : (
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {decks.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-3 px-4 py-3">
              <Link href={`/flashcards/${d.id}`} className="min-w-0 flex-1 truncate hover:underline">{d.title}</Link>
              <span className="shrink-0 text-xs text-muted">{d.cards} cards{d.due > 0 && <span className="ml-2 text-white">{d.due} due</span>}</span>
              {d.due > 0 && <Link href={`/flashcards/${d.id}/study`} className={btnGhost}>Study</Link>}
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}
