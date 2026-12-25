"use client";

import { Copy, Loader2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { btnPrimary, card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { cloneSharedDeck, getSharedDeck, type SharedDeck } from "@/lib/api";

export default function SharedDeckPage() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const [deck, setDeck] = useState<SharedDeck | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cloning, setCloning] = useState(false);

  useEffect(() => {
    getSharedDeck(token).then(setDeck).catch((e) => setError(errorMessage(e)));
  }, [token]);

  async function handleClone() {
    setCloning(true);
    setError(null);
    try {
      const res = await cloneSharedDeck(token);
      router.push(`/flashcards/${res.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setCloning(false);
    }
  }

  if (error && !deck) return <Page title="Shared Deck"><ErrorBox>{error}</ErrorBox></Page>;
  if (!deck) return <Page title="Shared Deck"><Spinner /></Page>;

  return (
    <Page title={deck.title}>
      <div className="mb-6 flex items-center justify-between">
        <p className="text-sm text-muted">{deck.card_count} cards</p>
        <button onClick={handleClone} disabled={cloning} className={btnPrimary}>
          {cloning ? <Loader2 className="size-4 animate-spin" /> : <Copy className="size-4" />}
          {cloning ? "Cloning…" : "Clone to My Decks"}
        </button>
      </div>
      {error && <ErrorBox>{error}</ErrorBox>}
      <ul className="space-y-3">
        {deck.cards.map((c, i) => (
          <li key={i} className={`${card} space-y-2`}>
            <p className="font-medium">{c.front}</p>
            <p className="text-sm text-muted">{c.back}</p>
          </li>
        ))}
      </ul>
    </Page>
  );
}
