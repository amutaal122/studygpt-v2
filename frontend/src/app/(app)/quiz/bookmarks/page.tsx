"use client";

import { Bookmark, BookmarkX, Check, Pencil, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { btnGhost, card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { bookmarkQuestion, listBookmarks, unbookmarkQuestion, type QuizBookmark } from "@/lib/api";

export default function BookmarksPage() {
  const [bookmarks, setBookmarks] = useState<QuizBookmark[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setBookmarks(await listBookmarks(200));
    } catch (e) {
      setError(errorMessage(e));
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function remove(questionId: string) {
    try {
      await unbookmarkQuestion(questionId);
      setBookmarks((prev) => prev?.filter((b) => b.question.id !== questionId) ?? null);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function updateNote(questionId: string, note: string | null) {
    try {
      await bookmarkQuestion(questionId, note ?? undefined);
      setBookmarks((prev) =>
        prev?.map((b) => (b.question.id === questionId ? { ...b, note } : b)) ?? null,
      );
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  const grouped = bookmarks
    ? Object.entries(
        bookmarks.reduce<Record<string, QuizBookmark[]>>((acc, bm) => {
          (acc[bm.quiz_title] ??= []).push(bm);
          return acc;
        }, {}),
      )
    : null;

  return (
    <Page title="Bookmarked Questions" action={<Link href="/quiz" className={btnGhost}>← Back to Quizzes</Link>}>
      {error && <ErrorBox>{error}</ErrorBox>}
      {bookmarks === null ? (
        <Spinner />
      ) : bookmarks.length === 0 ? (
        <div className="mt-12 text-center">
          <Bookmark className="mx-auto mb-4 size-12 text-muted" />
          <p className="text-muted">No bookmarked questions yet. Bookmark questions from your quiz results to review them here.</p>
        </div>
      ) : (
        <div className="space-y-8">
          {grouped!.map(([quizTitle, items]) => (
            <section key={quizTitle}>
              <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">{quizTitle}</h2>
              <ul className="space-y-3">
                {items.map((bm) => (
                  <BookmarkCard key={bm.id} bookmark={bm} onRemove={remove} onUpdateNote={updateNote} />
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </Page>
  );
}

function BookmarkCard({ bookmark: bm, onRemove, onUpdateNote }: {
  bookmark: QuizBookmark;
  onRemove: (questionId: string) => void;
  onUpdateNote: (questionId: string, note: string | null) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(bm.note ?? "");

  function save() {
    onUpdateNote(bm.question.id, draft.trim() || null);
    setEditing(false);
  }

  const q = bm.question;
  const correctAnswer =
    q.type === "mcq" && q.options ? q.options[Number(q.answer)] ?? q.answer
    : q.type === "tf" ? (q.answer === "true" ? "True" : "False")
    : q.answer;

  return (
    <li className={card}>
      <div className="mb-2 flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs uppercase tracking-wide text-muted">{q.topic}</p>
          <p dir="auto" className="font-medium">{q.question}</p>
        </div>
        <button onClick={() => onRemove(q.id)} className="shrink-0 rounded-lg p-1.5 text-muted transition hover:bg-white/10 hover:text-red-400" title="Remove bookmark">
          <BookmarkX className="size-4" />
        </button>
      </div>
      <p className="text-sm"><span className="text-muted">Correct answer: </span>{correctAnswer}</p>
      {q.explanation && <p className="mt-1 text-sm text-muted">{q.explanation}</p>}

      <div className="mt-3 border-t border-line pt-3">
        {editing ? (
          <div className="flex items-center gap-2">
            <input type="text" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={1000} placeholder="Add a note…"
              className="flex-1 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm outline-none focus:border-white/40"
              onKeyDown={(e) => { if (e.key === "Enter") save(); if (e.key === "Escape") setEditing(false); }} autoFocus />
            <button onClick={save} className="rounded-lg p-1.5 text-emerald-400 hover:bg-white/10"><Check className="size-4" /></button>
            <button onClick={() => setEditing(false)} className="rounded-lg p-1.5 text-muted hover:bg-white/10"><X className="size-4" /></button>
          </div>
        ) : (
          <button onClick={() => { setDraft(bm.note ?? ""); setEditing(true); }} className="flex items-center gap-1.5 text-sm text-muted hover:text-white">
            <Pencil className="size-3.5" />
            {bm.note ? bm.note : "Add a note…"}
          </button>
        )}
      </div>
    </li>
  );
}
