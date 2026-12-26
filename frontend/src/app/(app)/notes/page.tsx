"use client";

import { LayoutTemplate, NotebookPen, Pin, PinOff, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { btnPrimary, ErrorBox, errorMessage, Page, Spinner, when } from "@/components/ui";
import { api, type Note, type NoteItem } from "@/lib/api";

export default function NotesPage() {
  const router = useRouter();
  const [notes, setNotes] = useState<NoteItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    api<NoteItem[]>("/notes").then((r) => alive && setNotes(r)).catch((e) => alive && (setNotes([]), setError(errorMessage(e))));
    return () => { alive = false; };
  }, []);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const n = await api<Note>("/notes", { method: "POST", body: JSON.stringify({}) });
      setBusy(false); // this page is kept for the way back, so it must not stay busy
      router.push(`/notes/${n.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  async function togglePin(id: string, pinned: boolean) {
    try {
      await api(`/notes/${id}`, { method: "PATCH", body: JSON.stringify({ pinned: !pinned }) });
      setNotes((prev) => {
        if (!prev) return prev;
        const updated = prev.map((n) => (n.id === id ? { ...n, pinned: !pinned } : n));
        return updated.sort((a, b) => (a.pinned === b.pinned ? 0 : a.pinned ? -1 : 1));
      });
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <Page title="Notes" action={<div className="flex gap-2"><Link href="/notes/templates" className={btnPrimary + " no-underline"}><LayoutTemplate className="size-4" /> From Template</Link><button onClick={create} disabled={busy} className={btnPrimary}><Plus className="size-4" /> New note</button></div>}>
      {error && <ErrorBox>{error}</ErrorBox>}
      {notes === null ? <Spinner /> : notes.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line p-10 text-center text-muted">
          <NotebookPen className="mx-auto mb-2 size-6" /> No notes yet. Write your own, then select text and let the AI rewrite, expand or explain it.
        </p>
      ) : (
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {notes.map((n) => (
            <li key={n.id} className="group relative">
              <Link href={`/notes/${n.id}`} className="block px-4 py-3 pr-12 hover:bg-white/5">
                <div className="flex items-center justify-between gap-3">
                  <span dir="auto" className="truncate font-medium">
                    {n.pinned && <Pin className="mr-1 inline size-3.5 text-yellow-400" />}
                    {n.title}
                  </span>
                  <span className="shrink-0 text-xs text-muted">{when(n.updated_at)}</span>
                </div>
                {n.preview && <p dir="auto" className="mt-0.5 truncate text-sm text-muted">{n.preview}</p>}
              </Link>
              <button onClick={() => togglePin(n.id, n.pinned)}
                title={n.pinned ? "Unpin" : "Pin to top"}
                aria-label={n.pinned ? `Unpin ${n.title}` : `Pin ${n.title}`}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-2 text-muted opacity-0 hover:bg-white/10 hover:text-white focus:opacity-100 group-hover:opacity-100 pointer-coarse:opacity-100 pointer-coarse:p-3">
                {n.pinned ? <PinOff className="size-4" /> : <Pin className="size-4" />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}
