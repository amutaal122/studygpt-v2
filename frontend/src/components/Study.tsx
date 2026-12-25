"use client";

import { ArrowLeft, PartyPopper } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { btnGhost, ErrorBox, errorMessage, Page, Spinner } from "./ui";
import { api, logStudySession, type Card } from "@/lib/api";

type Rating = "again" | "hard" | "good" | "easy";
const RATINGS: { key: Rating; label: string; style: string }[] = [
  { key: "again", label: "Again", style: "border-red-400/50 hover:bg-red-400/10" },
  { key: "hard", label: "Hard", style: "border-amber-400/50 hover:bg-amber-400/10" },
  { key: "good", label: "Good", style: "border-emerald-400/50 hover:bg-emerald-400/10" },
  { key: "easy", label: "Easy", style: "border-sky-400/50 hover:bg-sky-400/10" },
];

/** A review session over the cards that are due now (one deck, or all decks). */
export function Study({ deckId }: { deckId?: string }) {
  const [queue, setQueue] = useState<Card[] | null>(null);
  const [total, setTotal] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reviewed, setReviewed] = useState(0);
  const openedAt = useRef(0);
  const reviewedRef = useRef(0);
  const flush = useCallback(() => {
    if (reviewedRef.current === 0) return;
    logStudySession("flashcards", (Date.now() - openedAt.current) / 1000, { deck_id: deckId ?? null, cards: reviewedRef.current });
    reviewedRef.current = 0;
    openedAt.current = Date.now();
  }, [deckId]);
  useEffect(() => { if (queue !== null && queue.length === 0) flush(); }, [queue, flush]);
  useEffect(() => { openedAt.current = Date.now(); }, []);
  useEffect(() => () => flush(), [flush]);

  useEffect(() => {
    let alive = true;
    api<{ cards: Card[] }>(`/flashcards/due?limit=50${deckId ? `&deck_id=${deckId}` : ""}`)
      .then((r) => { if (alive) { setQueue(r.cards); setTotal(r.cards.length); } })
      .catch((e) => { if (alive) { setQueue([]); setError(errorMessage(e)); } });
    return () => { alive = false; };
  }, [deckId]);

  const current = queue?.[0];

  const rate = useCallback(async (rating: Rating) => {
    if (!current || busy) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api<Card>(`/flashcards/cards/${current.id}/review`, { method: "POST", body: JSON.stringify({ rating }) });
      setReviewed((n) => n + 1);
      reviewedRef.current += 1;
      // A failed card comes back at the end of this session; anything else is done for now.
      setQueue((q) => (q ? [...q.slice(1), ...(rating === "again" ? [updated] : [])] : q));
      setFlipped(false);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }, [current, busy]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      if (!current) return;
      if (!flipped && (e.key === " " || e.key === "Enter")) { e.preventDefault(); setFlipped(true); }
      else if (flipped && /^[1-4]$/.test(e.key)) rate(RATINGS[Number(e.key) - 1].key);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, flipped, rate]);

  const back = deckId ? `/flashcards/${deckId}` : "/flashcards";

  return (
    <Page title="Study">
      <Link href={back} className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-white pointer-coarse:min-h-11"><ArrowLeft className="size-4" /> Back</Link>
      {error && <ErrorBox>{error}</ErrorBox>}
      {queue === null ? <Spinner /> : !current ? (
        <div className="rounded-2xl border border-line p-10 text-center">
          <PartyPopper className="mx-auto mb-3 size-8 text-muted" />
          <p className="text-lg">{total === 0 ? "Nothing is due right now." : `Done! You reviewed ${reviewed} card${reviewed === 1 ? "" : "s"}.`}</p>
          <Link href={back} className={`${btnGhost} mt-5`}>Back to decks</Link>
        </div>
      ) : (
        <>
          <p className="mb-3 text-sm text-muted">{queue.length} left · {current.topic}</p>
          <div className="min-h-64 rounded-3xl border border-line bg-surface/40 p-8">
            <p dir="auto" className="text-xl">{current.front}</p>
            {flipped && (
              <>
                <hr className="my-6 border-line" />
                <p dir="auto" className="text-lg text-white/90">{current.back}</p>
                {current.source?.filename && <p className="mt-4 text-xs text-muted">{current.source.filename}{current.source.page ? `, page ${current.source.page}` : ""}</p>}
              </>
            )}
          </div>
          {!flipped ? (
            <button onClick={() => setFlipped(true)} className="mt-5 w-full rounded-full bg-white py-3 font-medium text-black">Show answer <span className="ml-1 text-xs text-black/50">space</span></button>
          ) : (
            <div className="mt-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {RATINGS.map((r, i) => (
                <button key={r.key} onClick={() => rate(r.key)} disabled={busy} className={`rounded-2xl border px-3 py-3 text-sm transition disabled:opacity-50 ${r.style}`}>
                  <span className="block font-medium">{r.label}</span>
                  <span className="block text-xs text-muted">{current.next_intervals?.[r.key] ?? ""} · {i + 1}</span>
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </Page>
  );
}
