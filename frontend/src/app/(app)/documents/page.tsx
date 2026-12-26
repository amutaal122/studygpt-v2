"use client";

import { FileText, Loader2, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { filterBySubject, subjectsOf, UNSORTED } from "@/lib/subjects";
import { isPending, useDocuments } from "@/lib/useDocuments";
import type { Doc } from "@/lib/api";

const fmt = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

/** The subject box on a document: saves when the student leaves it or presses Enter, and only if it changed. */
function SubjectInput({ doc, options, onSave }: { doc: Doc; options: string; onSave: (id: string, subject: string) => Promise<boolean> }) {
  const [text, setText] = useState(doc.subject ?? "");
  const [seen, setSeen] = useState(doc.subject);
  if (doc.subject !== seen) { setSeen(doc.subject); setText(doc.subject ?? ""); } // follow the saved value
  async function commit() {
    const next = text.replace(/\s+/g, " ").trim();
    if (next === (doc.subject ?? "")) { setText(next); return; }
    if (!(await onSave(doc.id, next))) setText(doc.subject ?? ""); // refused: put the old value back
  }
  return (
    <input value={text} onChange={(e) => setText(e.target.value)} onBlur={commit} maxLength={40} list={options} placeholder="Subject"
      aria-label={`Subject for ${doc.filename}`} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
      className="mt-1 w-40 max-w-full rounded-lg border border-line bg-transparent px-2 py-1 text-xs outline-none focus:border-white/40 pointer-coarse:min-h-11 pointer-coarse:w-48" />
  );
}

export default function DocumentsPage() {
  const { docs, loaded, uploading, error, upload, remove, setSubject } = useDocuments();
  const [filter, setFilter] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const subjects = subjectsOf(docs);
  const unsorted = docs.filter((d) => !d.subject).length;
  const active = filter === null || filter === UNSORTED && unsorted > 0 || subjects.some((s) => s.name === filter) ? filter : null;
  const shown = filterBySubject(docs, active);
  // Only what is on screen: a tick on a file the subject filter is hiding must not get it deleted.
  const picked = shown.filter((d) => selected.has(d.id)).map((d) => d.id);
  const allPicked = shown.length > 0 && picked.length === shown.length;

  const toggle = (id: string) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const toggleAll = () => {
    setSelected((prev) => {
      const next = new Set(prev);
      for (const d of shown) if (allPicked) next.delete(d.id); else next.add(d.id);
      return next;
    });
  };
  const bulkDelete = async () => {
    const ids = picked;
    if (!ids.length) return;
    if (!window.confirm(`Delete ${ids.length} document${ids.length > 1 ? "s" : ""}? Summaries, quizzes and flashcards made from them are kept.`)) return;
    setBulkDeleting(true);
    for (const id of ids) await remove(id);
    setSelected((prev) => new Set([...prev].filter((id) => !ids.includes(id))));
    setBulkDeleting(false);
  };

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-16">
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-medium">Documents</h1>
        <div className="flex gap-2">
          {picked.length > 0 && (
            <button onClick={bulkDelete} disabled={bulkDeleting}
              className="flex items-center gap-2 rounded-full border border-red-500/40 px-4 py-2 text-sm font-medium text-red-300 hover:bg-red-500/10 disabled:opacity-60 pointer-coarse:min-h-11">
              {bulkDeleting ? <Loader2 className="size-4 animate-spin" /> : <Trash2 className="size-4" />} Delete {picked.length}
            </button>
          )}
          <button onClick={() => fileRef.current?.click()} disabled={uploading}
            className="flex items-center gap-2 rounded-full bg-white px-4 py-2 text-sm font-medium text-black disabled:opacity-60 pointer-coarse:min-h-11">
            {uploading ? <Loader2 className="size-4 animate-spin" /> : <Upload className="size-4" />} Upload
          </button>
        </div>
        <input ref={fileRef} type="file" hidden accept=".pdf,.doc,.docx,.ppt,.pptx,.txt"
          onChange={async (e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) await upload(f); }} />
      </div>
      {error && <p role="alert" className="mb-4 rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-200">{error}</p>}
      {!loaded ? (
        <Loader2 className="mx-auto size-5 animate-spin text-muted" />
      ) : docs.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line p-10 text-center text-muted">
          No documents yet. Upload a PDF, DOCX, PPTX or TXT file and ask questions about it in chat.
        </p>
      ) : (
        <>
        <datalist id="subject-options">{subjects.map((s) => <option key={s.name} value={s.name} />)}</datalist>
        {(subjects.length > 0) && (
          <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Filter by subject">
            {[{ key: null, label: `All (${docs.length})` }, ...subjects.map((s) => ({ key: s.name, label: `${s.name} (${s.total})` })),
              ...(unsorted > 0 ? [{ key: UNSORTED, label: `No subject (${unsorted})` }] : [])].map((c) => (
              <button key={c.key ?? "all"} aria-pressed={active === c.key} onClick={() => setFilter(c.key)}
                className={`rounded-full border px-3 py-1 text-sm transition hover:bg-white/10 pointer-coarse:min-h-11 pointer-coarse:px-4 ${active === c.key ? "border-white bg-white/10" : "border-line"}`}>{c.label}</button>
            ))}
          </div>
        )}
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {shown.length > 1 && (
            <li className="flex items-center gap-3 px-4 py-2">
              <input type="checkbox" checked={allPicked}
                onChange={toggleAll} aria-label="Select all documents"
                className="size-4 accent-white pointer-coarse:size-5" />
              <span className="text-xs text-muted">{picked.length > 0 ? `${picked.length} selected` : "Select all"}</span>
            </li>
          )}
          {shown.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-4 py-3">
              <input type="checkbox" checked={selected.has(d.id)} onChange={() => toggle(d.id)}
                aria-label={`Select ${d.filename}`} className="size-4 shrink-0 accent-white pointer-coarse:size-5" />
              <FileText className="size-5 shrink-0 text-muted" />
              <div className="min-w-0 flex-1">
                <p className="truncate">{d.filename}</p>
                <p className="text-xs text-muted">{fmt(d.size_bytes)}</p>
                <SubjectInput doc={d} options="subject-options" onSave={setSubject} />
              </div>
              {isPending(d) ? (
                <span className="flex items-center gap-1.5 text-sm text-muted"><Loader2 className="size-3.5 animate-spin" /> Processing</span>
              ) : d.status === "failed" ? (
                <span className="text-sm text-red-300" title={d.error ?? ""}>Failed</span>
              ) : (
                <span className="text-sm text-emerald-300">Ready</span>
              )}
              <button
                aria-label={`Delete ${d.filename}`}
                title="Delete"
                disabled={deleting === d.id}
                onClick={async () => {
                  if (!window.confirm(`Delete "${d.filename}"? Saved summaries, quizzes and flashcards made from it are kept.`)) return;
                  setDeleting(d.id);
                  await remove(d.id);
                  setDeleting(null);
                  setSelected((s) => { const n = new Set(s); n.delete(d.id); return n; });
                }}
                className="rounded-full p-2 text-muted hover:bg-white/10 hover:text-red-300 disabled:opacity-50 pointer-coarse:p-3.5">
                {deleting === d.id ? <Loader2 className="size-4 animate-spin" /> : <Trash2 className="size-4" />}
              </button>
            </li>
          ))}
        </ul>
        </>
      )}
    </div>
  );
}
