"use client";

import { Download, Files, Loader2, ShieldAlert, Trash2 } from "lucide-react";
import { useState } from "react";
import { btnGhost, card, ErrorBox, errorMessage } from "@/components/ui";
import { api, fetchMyFile } from "@/lib/api";
import { downloadBlob, downloadText } from "@/lib/download";

const input = "w-full rounded-xl border border-line bg-transparent px-3 py-2 text-sm outline-none focus:border-white/40";

const CONFIRM_WORD = "DELETE";

/** Download everything as a file, or delete everything. Deleting needs the word typed, so it cannot happen by a stray tap. */
export function YourData() {
  const [busy, setBusy] = useState<"export" | "files" | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const [open, setOpen] = useState(false);

  async function download() {
    setBusy("export");
    setError(null);
    try {
      const data = await api<unknown>("/me/export");
      downloadText("studygpt-data.json", JSON.stringify(data, null, 2), "application/json");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  async function downloadFiles() {
    setBusy("files");
    setError(null);
    const missing: string[] = [];
    try {
      const { documents } = await api<{ documents: { id: string; filename: string }[] }>("/me/export");
      for (const d of documents) {
        try { downloadBlob(d.filename, await fetchMyFile(d.id)); } catch { missing.push(d.filename); }
      }
      if (!documents.length) setError("You have no uploaded files.");
      else if (missing.length) setError(`Could not download: ${missing.join(", ")}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  async function wipe(e: React.FormEvent) {
    e.preventDefault();
    setBusy("delete");
    setError(null);
    try {
      await api("/me/delete-data", { method: "POST", body: JSON.stringify({ confirm: CONFIRM_WORD }) });
      window.location.reload(); // reload: nothing from the deleted data stays on screen
    } catch (err) {
      setError(errorMessage(err));
      setBusy(null);
    }
  }

  return (
    <section className={`${card} mt-6`}>
      <h2 className="mb-1 flex items-center gap-2 font-medium"><ShieldAlert className="size-4" /> Your data</h2>
      <p className="text-sm text-muted">
        Download everything you made (chats, notes, summaries, quizzes, flashcards, plans) as one file, and your
        uploaded files separately. Your own API keys are never exported.
      </p>
      {error && <div className="mt-3"><ErrorBox>{error}</ErrorBox></div>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button onClick={download} disabled={busy !== null} className={btnGhost}>
          {busy === "export" ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />} Download my data
        </button>
        <button onClick={downloadFiles} disabled={busy !== null} className={btnGhost}>
          {busy === "files" ? <Loader2 className="size-4 animate-spin" /> : <Files className="size-4" />} Download my files
        </button>
        {!open && <button onClick={() => setOpen(true)} className={`${btnGhost} text-red-300`}><Trash2 className="size-4" /> Delete all my data</button>}
      </div>
      {open && (
        <form onSubmit={wipe} className="mt-4 space-y-3 rounded-xl border border-red-500/40 bg-red-500/10 p-4">
          <p className="text-sm text-red-200">
            This permanently deletes your documents, chats, notes, summaries, quizzes, flashcards, study plans, share links and
            saved API keys. It cannot be undone. Your sign-in, plan and usage meter stay.
          </p>
          <label className="block text-sm">
            <span className="mb-1 block text-muted">Type {CONFIRM_WORD} to confirm</span>
            <input value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" autoCapitalize="characters" className={input} />
          </label>
          <div className="flex flex-wrap gap-2">
            <button disabled={typed !== CONFIRM_WORD || busy !== null} className="inline-flex items-center justify-center gap-2 rounded-full bg-red-500 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-red-400 disabled:opacity-40 pointer-coarse:min-h-11">
              {busy === "delete" ? <Loader2 className="size-4 animate-spin" /> : <Trash2 className="size-4" />} Delete everything
            </button>
            <button type="button" onClick={() => { setOpen(false); setTyped(""); setError(null); }} className={btnGhost}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  );
}
