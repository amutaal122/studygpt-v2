"use client";

import { Check, Layers, Link2, Loader2, Share2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useBackgroundJob } from "@/components/AppContext";
import { BackgroundHint, btnGhost, btnPrimary, card, DocPicker, ErrorBox, errorMessage, Field, LEVEL_OPTIONS, Page, Select, Spinner } from "@/components/ui";
import { api, shareDeck, type DeckListItem, type FlashStats, type Level } from "@/lib/api";

export default function FlashcardsPage() {
  const router = useRouter();
  const { busy, run } = useBackgroundJob();
  const [decks, setDecks] = useState<DeckListItem[] | null>(null);
  const [stats, setStats] = useState<FlashStats | null>(null);
  const [docs, setDocs] = useState<string[]>([]);
  const [n, setN] = useState(10);
  const [level, setLevel] = useState<Level | "">("");
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [copied, setCopied] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<DeckListItem[]>("/flashcards/decks").then((r) => alive && setDecks(r)).catch((e) => alive && (setDecks([]), setError(errorMessage(e))));
    api<FlashStats>("/flashcards/stats").then((r) => alive && setStats(r)).catch(() => {});
    return () => { alive = false; };
  }, []);

  async function handleImport(ev: React.ChangeEvent<HTMLInputElement>) {
    const file = ev.target.files?.[0];
    if (!file) return;
    ev.target.value = "";
    setImporting(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const d = await api<{ id: string }>("/flashcards/decks/import", { method: "POST", body: form });
      setImporting(false); // this page is kept for the way back, so it must not stay busy
      router.push(`/flashcards/${d.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setImporting(false);
    }
  }

  async function handleShare(d: DeckListItem) {
    try {
      let token = d.share_token;
      if (!token) {
        token = (await shareDeck(d.id)).share_url.split("/").pop()!;
        setDecks((prev) => prev?.map((x) => (x.id === d.id ? { ...x, share_token: token } : x)) ?? null);
      }
      await navigator.clipboard.writeText(`${window.location.origin}/shared/deck/${token}`);
      setCopied(d.id);
      setTimeout(() => setCopied(null), 2000);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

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
        <div className="flex flex-wrap gap-3">
          <button disabled={busy} className={btnPrimary}>
            {busy ? <Loader2 className="size-4 animate-spin" /> : <Layers className="size-4" />}
            {busy ? "Making cards…" : "Make flashcards"}
          </button>
          <button type="button" disabled={importing} onClick={() => fileRef.current?.click()}
            className={`${btnGhost} pointer-coarse:min-h-11`}>
            {importing ? <Loader2 className="size-4 animate-spin" /> : <Upload className="size-4" />}
            {importing ? "Importing…" : "Import CSV / TSV"}
          </button>
          <input ref={fileRef} type="file" accept=".csv,.tsv,.txt" className="hidden" onChange={handleImport} />
        </div>
        {busy && <p className="text-xs text-muted"><BackgroundHint /></p>}
      </form>

      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Your decks</h2>
      {decks === null ? <Spinner /> : decks.length === 0 ? <p className="text-sm text-muted">No decks yet.</p> : (
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {decks.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-3 px-4 py-3">
              <Link href={`/flashcards/${d.id}`} className="min-w-0 flex-1 truncate hover:underline">{d.title}</Link>
              {d.share_token && <span className="shrink-0 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-400">Shared</span>}
              <span className="shrink-0 text-xs text-muted">{d.cards} cards{d.due > 0 && <span className="ml-2 text-white">{d.due} due</span>}</span>
              <button onClick={() => handleShare(d)} className={btnGhost} title={d.share_token ? "Copy share link" : "Share deck"}>
                {copied === d.id ? <Check className="size-4 text-emerald-400" /> : d.share_token ? <Link2 className="size-4" /> : <Share2 className="size-4" />}
              </button>
              {d.due > 0 && <Link href={`/flashcards/${d.id}/study`} className={btnGhost}>Study</Link>}
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}
