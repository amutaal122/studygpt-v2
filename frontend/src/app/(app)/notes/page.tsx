"use client";

import { NotebookPen, Plus } from "lucide-react";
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
      router.push(`/notes/${n.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <Page title="Notes" action={<button onClick={create} disabled={busy} className={btnPrimary}><Plus className="size-4" /> New note</button>}>
      {error && <ErrorBox>{error}</ErrorBox>}
      {notes === null ? <Spinner /> : notes.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line p-10 text-center text-muted">
          <NotebookPen className="mx-auto mb-2 size-6" /> No notes yet. Write your own, then select text and let the AI rewrite, expand or explain it.
        </p>
      ) : (
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {notes.map((n) => (
            <li key={n.id}>
              <Link href={`/notes/${n.id}`} className="block px-4 py-3 hover:bg-white/5">
                <div className="flex items-center justify-between gap-3">
                  <span dir="auto" className="truncate font-medium">{n.title}</span>
                  <span className="shrink-0 text-xs text-muted">{when(n.updated_at)}</span>
                </div>
                {n.preview && <p dir="auto" className="mt-0.5 truncate text-sm text-muted">{n.preview}</p>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}
