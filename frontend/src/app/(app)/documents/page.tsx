"use client";

import { FileText, Loader2, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { isPending, useDocuments } from "@/lib/useDocuments";

const fmt = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

export default function DocumentsPage() {
  const { docs, loaded, uploading, error, upload, remove } = useDocuments();
  const [deleting, setDeleting] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-16">
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-medium">Documents</h1>
        <button onClick={() => fileRef.current?.click()} disabled={uploading}
          className="flex items-center gap-2 rounded-full bg-white px-4 py-2 text-sm font-medium text-black disabled:opacity-60 pointer-coarse:min-h-11">
          {uploading ? <Loader2 className="size-4 animate-spin" /> : <Upload className="size-4" />} Upload
        </button>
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
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {docs.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-4 py-3">
              <FileText className="size-5 shrink-0 text-muted" />
              <div className="min-w-0 flex-1">
                <p className="truncate">{d.filename}</p>
                <p className="text-xs text-muted">{fmt(d.size_bytes)}</p>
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
                }}
                className="rounded-full p-2 text-muted hover:bg-white/10 hover:text-red-300 disabled:opacity-50 pointer-coarse:p-3.5">
                {deleting === d.id ? <Loader2 className="size-4 animate-spin" /> : <Trash2 className="size-4" />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
