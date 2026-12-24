"use client";

import { ArrowLeft, Download, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ShareButton } from "@/components/ShareButton";
import { btnGhost, btnPrimary, card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, download, type Card, type DeckDetail } from "@/lib/api";

const area = "w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40";

export default function DeckPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [deck, setDeck] = useState<DeckDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [front, setFront] = useState("");
  const [back, setBack] = useState("");
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    let alive = true;
    api<DeckDetail>(`/flashcards/decks/${id}`).then((r) => alive && setDeck(r)).catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, [id]);

  const guard = async (fn: () => Promise<void>) => {
    setError(null);
    try { await fn(); } catch (e) { setError(errorMessage(e)); }
  };
  const patchCards = (fn: (c: Card[]) => Card[]) => setDeck((d) => (d ? { ...d, cards: fn(d.cards) } : d));

  const save = (cardId: string) => guard(async () => {
    const c = await api<Card>(`/flashcards/cards/${cardId}`, { method: "PATCH", body: JSON.stringify({ front, back }) });
    patchCards((cs) => cs.map((x) => (x.id === cardId ? c : x)));
    setEditing(null);
  });
  const add = () => guard(async () => {
    const c = await api<Card>(`/flashcards/decks/${id}/cards`, { method: "POST", body: JSON.stringify({ front, back }) });
    patchCards((cs) => [...cs, c]);
    setAdding(false); setFront(""); setBack("");
  });
  const removeCard = (cardId: string) => window.confirm("Delete this card?") && guard(async () => {
    await api(`/flashcards/cards/${cardId}`, { method: "DELETE" });
    patchCards((cs) => cs.filter((x) => x.id !== cardId));
  });
  const removeDeck = () => window.confirm("Delete this deck and all its cards?") && guard(async () => {
    await api(`/flashcards/decks/${id}`, { method: "DELETE" });
    router.replace("/flashcards");
  });

  const due = deck?.cards.filter((c) => new Date(c.due_at) <= new Date()).length ?? 0;

  return (
    <Page title={deck?.title ?? "Deck"} action={deck ? (
      <div className="flex gap-2">
        <ShareButton kind="deck" itemId={id} />
        {due > 0 && <Link href={`/flashcards/${id}/study`} className={btnPrimary}>Study {due} due</Link>}
      </div>
    ) : undefined}>
      <Link href="/flashcards" className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-white pointer-coarse:min-h-11"><ArrowLeft className="size-4" /> All decks</Link>
      {error && <ErrorBox>{error}</ErrorBox>}
      {!deck && !error && <Spinner />}
      {deck && (
        <>
          <div className="mb-4 flex flex-wrap gap-2">
            <button onClick={() => { setAdding(true); setEditing(null); setFront(""); setBack(""); }} className={btnGhost}><Plus className="size-4" /> Add card</button>
            <button onClick={() => guard(() => download(`/flashcards/decks/${id}/export`, "deck.tsv"))} className={btnGhost}><Download className="size-4" /> Export for Anki</button>
            <button onClick={removeDeck} className={`${btnGhost} ml-auto text-red-300`}><Trash2 className="size-4" /> Delete deck</button>
          </div>

          {adding && (
            <div className={`${card} mb-3 space-y-2`}>
              <textarea dir="auto" aria-label="Front" placeholder="Front (question)" rows={2} value={front} onChange={(e) => setFront(e.target.value)} className={area} />
              <textarea dir="auto" aria-label="Back" placeholder="Back (answer)" rows={3} value={back} onChange={(e) => setBack(e.target.value)} className={area} />
              <div className="flex gap-2"><button onClick={add} disabled={!front.trim() || !back.trim()} className={btnPrimary}>Add</button><button onClick={() => setAdding(false)} className={btnGhost}>Cancel</button></div>
            </div>
          )}

          <ul className="space-y-3">
            {deck.cards.map((c) => (
              <li key={c.id} className={card}>
                {editing === c.id ? (
                  <div className="space-y-2">
                    <textarea dir="auto" aria-label="Front" rows={2} value={front} onChange={(e) => setFront(e.target.value)} className={area} />
                    <textarea dir="auto" aria-label="Back" rows={3} value={back} onChange={(e) => setBack(e.target.value)} className={area} />
                    <div className="flex gap-2"><button onClick={() => save(c.id)} disabled={!front.trim() || !back.trim()} className={btnPrimary}>Save</button><button onClick={() => setEditing(null)} className={btnGhost}>Cancel</button></div>
                  </div>
                ) : (
                  <>
                    <p dir="auto" className="font-medium">{c.front}</p>
                    <p dir="auto" className="mt-1 text-sm text-muted">{c.back}</p>
                    <div className="mt-3 flex items-center justify-between text-xs text-muted">
                      <span>{c.topic}{c.source?.filename ? ` · ${c.source.filename}${c.source.page ? ` p.${c.source.page}` : ""}` : ""}{c.new ? " · new" : ` · every ${c.interval_days}d`}</span>
                      <span className="flex gap-3">
                        <button onClick={() => { setEditing(c.id); setAdding(false); setFront(c.front); setBack(c.back); }} className="hover:text-white">Edit</button>
                        <button onClick={() => removeCard(c.id)} className="hover:text-red-300">Delete</button>
                      </span>
                    </div>
                  </>
                )}
              </li>
            ))}
          </ul>
          {deck.cards.length === 0 && <p className="text-sm text-muted">This deck is empty.</p>}
        </>
      )}
    </Page>
  );
}
