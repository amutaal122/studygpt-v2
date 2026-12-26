"use client";

import { Copy, Loader2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { btnPrimary, card, ErrorBox, errorMessage, Spinner } from "@/components/ui";
import { rememberAfterLogin } from "@/lib/afterLogin";
import { API_URL, cloneSharedDeck, type SharedDeck } from "@/lib/api";
import { useAuth } from "@/lib/auth";

// The token is only known at request time, so the part that reads it streams in after the static shell.
export default function SharedDeckPage() {
  return <Suspense fallback={<div className="pt-16"><Spinner /></div>}><SharedDeck /></Suspense>;
}

function SharedDeck() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const { session } = useAuth();
  const [deck, setDeck] = useState<SharedDeck | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cloning, setCloning] = useState(false);

  useEffect(() => {
    let alive = true;
    fetch(`${API_URL}/flashcards/shared/${encodeURIComponent(token)}`)
      .then(async (r) => {
        if (!r.ok) throw new Error(r.status === 404 ? "This link does not exist or is no longer shared." : "Could not load this deck. Please try again.");
        return (await r.json()) as SharedDeck;
      })
      .then((d) => alive && setDeck(d))
      .catch((e: Error) => alive && setError(e.message.startsWith("Failed to fetch") ? "Cannot reach the server. Please try again." : e.message));
    return () => { alive = false; };
  }, [token]);

  async function handleClone() {
    if (!session) {
      rememberAfterLogin(`/shared/deck/${token}`);
      router.push("/login");
      return;
    }
    setCloning(true);
    setError(null);
    try {
      const res = await cloneSharedDeck(token);
      setCloning(false); // this page may be kept for the way back, so it must not stay busy
      router.push(`/flashcards/${res.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setCloning(false);
    }
  }

  return (
    <main className="mx-auto max-w-2xl px-4 py-10">
      {error && !deck ? <ErrorBox>{error}</ErrorBox> : !deck ? <Spinner /> : (
        <>
          <h1 dir="auto" className="mb-1 text-2xl font-semibold">{deck.title}</h1>
          <div className="mb-6 flex items-center justify-between gap-3">
            <p className="text-sm text-muted">{deck.card_count} cards</p>
            <button onClick={handleClone} disabled={cloning} className={btnPrimary}>
              {cloning ? <Loader2 className="size-4 animate-spin" /> : <Copy className="size-4" />}
              {cloning ? "Cloning…" : session ? "Clone to my decks" : "Sign in to clone"}
            </button>
          </div>
          {error && <ErrorBox>{error}</ErrorBox>}
          <ul className="space-y-3">
            {deck.cards.map((c, i) => (
              <li key={i} className={`${card} space-y-2`}>
                <p dir="auto" className="font-medium">{c.front}</p>
                <p dir="auto" className="text-sm text-muted">{c.back}</p>
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}
