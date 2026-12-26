"use client";

import { BookmarkPlus, Layers, Loader2, NotebookPen, ScrollText } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AudioOverview } from "@/components/AudioOverview";
import { Markdown } from "@/components/Markdown";
import { btnPrimary, ErrorBox, errorMessage, Spinner, when } from "@/components/ui";
import { rememberAfterLogin } from "@/lib/afterLogin";
import { api, API_URL, type PublicItem, type Source } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const ICON = { summary: ScrollText, note: NotebookPen, deck: Layers };
const LABEL = { summary: "Summary", note: "Note", deck: "Flashcards" };

export default function SharedPage() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const { session } = useAuth();
  const [item, setItem] = useState<PublicItem | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let alive = true;
    fetch(`${API_URL}/public/${encodeURIComponent(token)}`)
      .then(async (r) => {
        if (!r.ok) throw new Error(r.status === 404 ? "This link does not exist or is no longer shared." : "Could not load this page. Please try again.");
        return (await r.json()) as PublicItem;
      })
      .then((r) => alive && setItem(r))
      .catch((e: Error) => alive && setError(e.message.startsWith("Failed to fetch") ? "Cannot reach the server. Please try again." : e.message));
    return () => { alive = false; };
  }, [token]);

  async function saveCopy() {
    if (!session) {
      rememberAfterLogin(`/s/${token}`);
      router.push("/login");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const r = await api<{ kind: "note" | "deck"; id: string }>(`/public/${encodeURIComponent(token)}/copy`, { method: "POST" });
      setSaving(false); // this page may be kept for the way back, so it must not stay busy
      router.push(r.kind === "deck" ? `/flashcards/${r.id}` : `/notes/${r.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setSaving(false);
    }
  }

  const Icon = item ? ICON[item.kind] : ScrollText;
  const sources: Source[] = item?.kind === "summary"
    ? item.sources.map((s) => ({ n: s.n, filename: s.filename, page: s.page, document_id: "", heading: null }))
    : [];

  return (
    <div className="h-full overflow-y-auto">
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-4 py-3">
          <Link href="/" className="inline-flex min-h-11 items-center font-semibold tracking-tight">StudyGPT</Link>
          {item && (
            <button onClick={saveCopy} disabled={saving} className={btnPrimary}>
              {saving ? <Loader2 className="size-4 animate-spin" /> : <BookmarkPlus className="size-4" />}
              {session ? "Save a copy" : "Sign in to save a copy"}
            </button>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-8">
        {error && <ErrorBox>{error}</ErrorBox>}
        {!item && !error && <Spinner />}
        {item && (
          <>
            <p className="mb-1 flex items-center gap-1.5 text-xs uppercase tracking-wide text-muted">
              <Icon className="size-3.5" /> Shared {LABEL[item.kind].toLowerCase()} · {when(item.updated_at)}
            </p>
            <h1 dir="auto" className="mb-6 text-2xl font-semibold">{item.title}</h1>
            {item.kind === "deck" ? (
              <ol className="space-y-2">
                {item.cards.map((c, i) => (
                  <li key={i}>
                    <details className="group rounded-2xl border border-line">
                      <summary dir="auto" className="cursor-pointer list-none px-4 py-3 hover:bg-white/5">
                        <span className="mr-2 text-xs text-muted">{i + 1}.</span>{c.front}
                        <span className="float-right text-xs text-muted group-open:hidden">Show answer</span>
                      </summary>
                      <p dir="auto" className="whitespace-pre-wrap border-t border-line px-4 py-3 text-muted">{c.back}</p>
                    </details>
                  </li>
                ))}
                {item.cards.length === 0 && <p className="text-sm text-muted">This deck has no cards yet.</p>}
              </ol>
            ) : item.kind === "summary" && item.summary_kind === "audio" ? (
              <AudioOverview content={item.content} sources={sources} />
            ) : (
              <Markdown text={item.content} sources={sources} />
            )}
            {item.kind === "summary" && item.sources.length > 0 && (
              <p className="mt-6 text-xs text-muted">
                Sources: {item.sources.map((s) => `[${s.n}] ${s.filename}${s.page ? `, p. ${s.page}` : ""}`).join(" · ")}
              </p>
            )}
            <p className="mt-10 border-t border-line pt-4 text-center text-xs text-muted">
              Made with <Link href="/" className="underline hover:text-white">StudyGPT</Link>: study from your own notes, with sources you can check.
            </p>
          </>
        )}
      </main>
    </div>
  );
}
