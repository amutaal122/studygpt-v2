"use client";

import { ArrowLeft, Download, Eye, Layers, Loader2, Pencil, Printer, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApp, useBackgroundJob } from "@/components/AppContext";
import { Markdown } from "@/components/Markdown";
import { ShareButton } from "@/components/ShareButton";
import { SpeakButton } from "@/components/SpeakButton";
import { downloadText, fileName } from "@/lib/download";
import { BackgroundHint, btnGhost, btnPrimary, ErrorBox, errorMessage, Spinner } from "@/components/ui";
import { api, type Note, type NoteAction } from "@/lib/api";

const ACTIONS: { value: NoteAction; label: string; hint: string }[] = [
  { value: "rewrite", label: "Rewrite", hint: "Clearer and better organised" },
  { value: "expand", label: "Expand", hint: "Add explanation and detail" },
  { value: "explain", label: "Explain", hint: "Explain it in plain words" },
  { value: "simplify", label: "Simplify", hint: "Simpler words and shorter sentences" },
  { value: "fix", label: "Fix", hint: "Spelling and grammar only" },
];
const MAX_SELECTION = 4000;

type Suggestion = { action: NoteAction; text: string; start: number; end: number; original: string };

export default function NoteEditor() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { refreshUsage } = useApp();
  const [note, setNote] = useState<Note | null>(null);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [saved, setSaved] = useState<"saved" | "saving" | "error">("saved");
  const [preview, setPreview] = useState(false);
  const [sel, setSel] = useState<[number, number]>([0, 0]);
  const [busy, setBusy] = useState<NoteAction | null>(null);
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const job = useBackgroundJob();
  const area = useRef<HTMLTextAreaElement>(null);
  const dirty = useRef<{ title?: string; content?: string }>({});
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    let alive = true;
    api<Note>(`/notes/${id}`)
      .then((n) => { if (alive) { setNote(n); setTitle(n.title); setContent(n.content); } })
      .catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, [id]);

  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    const body = dirty.current;
    if (body.title === undefined && body.content === undefined) return;
    dirty.current = {};
    setSaved("saving");
    try {
      await api(`/notes/${id}`, { method: "PATCH", body: JSON.stringify(body) });
      setSaved(Object.keys(dirty.current).length ? "saving" : "saved");
    } catch {
      dirty.current = { ...body, ...dirty.current };  // keep unsaved edits so the next attempt retries them
      setSaved("error");
    }
  }, [id]);

  const edit = useCallback((patch: { title?: string; content?: string }) => {
    dirty.current = { ...dirty.current, ...patch };
    setSaved("saving");
    clearTimeout(timer.current);
    timer.current = setTimeout(flush, 1000);
  }, [flush]);

  // Save what is pending when leaving the page or hiding the tab, and retry as soon as the connection is back.
  useEffect(() => {
    const hide = () => { if (document.visibilityState === "hidden") void flush(); };
    const online = () => void flush();
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("online", online);
    return () => { document.removeEventListener("visibilitychange", hide); window.removeEventListener("online", online); void flush(); };
  }, [flush]);

  const selected = content.slice(sel[0], sel[1]);
  const canAssist = selected.trim().length > 0 && selected.length <= MAX_SELECTION && busy === null;

  async function assist(action: NoteAction) {
    setError(null);
    setSuggestion(null);
    setBusy(action);
    const [start, end] = sel;
    try {
      const r = await api<{ text: string }>(`/notes/${id}/assist`, { method: "POST", body: JSON.stringify({ action, text: content.slice(start, end) }) });
      refreshUsage();
      setSuggestion({ action, text: r.text, start, end, original: content.slice(start, end) });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  function accept(mode: "replace" | "below") {
    if (!suggestion) return;
    const { start, end, text, original } = suggestion;
    // The note may have been edited while the AI was working: only touch it if the selection is unchanged.
    if (content.slice(start, end) !== original) {
      setSuggestion(null);
      setError("The note changed while the AI was working. Select the text again and retry.");
      return;
    }
    const next = mode === "replace" ? content.slice(0, start) + text + content.slice(end) : content.slice(0, end) + `\n\n${text}` + content.slice(end);
    setContent(next);
    edit({ content: next });
    setSuggestion(null);
    requestAnimationFrame(() => area.current?.focus());
  }

  async function remove() {
    if (!window.confirm("Delete this note?")) return;
    dirty.current = {};
    clearTimeout(timer.current);
    try {
      await api(`/notes/${id}`, { method: "DELETE" });
      router.replace("/notes");
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function makeCards() {
    setError(null);
    await flush();
    job.run({
      label: `Flashcards: ${title.trim() || "Untitled note"}`,
      work: () => api<{ id: string }>(`/notes/${id}/flashcards`, { method: "POST", body: JSON.stringify({ n_cards: 10 }) }),
      href: (d) => `/flashcards/${d.id}`,
      onDone: (d) => router.push(`/flashcards/${d.id}`),
      onError: setError,
    });
  }

  if (!note) return <div className="p-16">{error ? <ErrorBox>{error}</ErrorBox> : <Spinner />}</div>;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-3xl px-4 pb-10 pt-16">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-2 print:hidden">
          <div className="flex items-center gap-3">
            <Link href="/notes" onClick={() => void flush()} className="flex items-center gap-1 text-sm text-muted hover:text-white pointer-coarse:min-h-11"><ArrowLeft className="size-4" /> Notes</Link>
            <span className="text-xs text-muted" role="status">{saved === "saving" ? "Saving…" : saved === "error" ? "Not saved. Retrying when you edit or reconnect." : "Saved"}</span>
          </div>
          <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Note actions">
            <button onClick={() => setPreview((p) => !p)} className={btnGhost} aria-pressed={preview} aria-label={preview ? "Edit" : "Preview"}>
              {preview ? <Pencil className="size-4" /> : <Eye className="size-4" />}<span className="hidden sm:inline">{preview ? "Edit" : "Preview"}</span>
            </button>
            <SpeakButton text={content} className={btnGhost} label="Listen" />
            <button onClick={() => downloadText(fileName(title || "Untitled", "md"), `# ${title || "Untitled"}\n\n${content}\n`)} aria-label="Download as Markdown" title="Download (.md)" className={btnGhost}><Download className="size-4" /></button>
            <button onClick={() => { setPreview(true); setTimeout(() => window.print(), 50); }} aria-label="Print or save as PDF" title="Print / save as PDF" className={btnGhost}><Printer className="size-4" /></button>
            <button onClick={makeCards} disabled={job.busy} aria-label="Make flashcards from this note" title="Make flashcards" className={btnGhost}>
              {job.busy ? <Loader2 className="size-4 animate-spin" /> : <Layers className="size-4" />}
            </button>
            <ShareButton kind="note" itemId={id} />
            <button onClick={remove} aria-label="Delete note" title="Delete" className={btnGhost}><Trash2 className="size-4" /></button>
          </div>
        </div>
        {job.busy && <p className="mb-3 text-xs text-muted"><BackgroundHint /></p>}

        <input dir="auto" value={title} maxLength={200} aria-label="Note title" placeholder="Untitled"
          onChange={(e) => { setTitle(e.target.value); edit({ title: e.target.value }); }}
          className="mb-4 w-full bg-transparent text-3xl font-medium outline-none placeholder:text-muted" />

        {error && <ErrorBox>{error}</ErrorBox>}

        {!preview && (
          <div className="mb-3 flex flex-wrap items-center gap-2" role="toolbar" aria-label="AI help for the selected text">
            {ACTIONS.map((a) => (
              <button key={a.value} disabled={!canAssist} onClick={() => assist(a.value)} title={a.hint} className={btnGhost}>
                {busy === a.value && <Loader2 className="size-4 animate-spin" />}{a.label}
              </button>
            ))}
            <span className="text-xs text-muted">
              {selected.length > MAX_SELECTION ? "Select less text (up to 4,000 characters)." : selected.trim() ? `${selected.length} characters selected` : "Select some text to use AI help."}
            </span>
          </div>
        )}

        {suggestion && (
          <div className="mb-3 rounded-2xl border border-line bg-surface/40 p-4" role="region" aria-label="AI suggestion">
            <p className="mb-2 text-xs uppercase tracking-wide text-muted">Suggestion ({suggestion.action})</p>
            <div className="mb-3 max-h-72 overflow-y-auto"><Markdown text={suggestion.text} sources={[]} /></div>
            <div className="flex flex-wrap gap-2">
              <button onClick={() => accept("replace")} className={btnPrimary}>Replace selection</button>
              <button onClick={() => accept("below")} className={btnGhost}>Insert below</button>
              <button onClick={() => setSuggestion(null)} className={btnGhost}>Dismiss</button>
            </div>
          </div>
        )}

        {/* Word count and reading time */}
        {content.trim() && (
          <p className="mb-2 text-xs text-muted print:hidden">
            {(() => { const w = content.trim().split(/\s+/).length; return `${w.toLocaleString()} word${w === 1 ? "" : "s"} · ~${Math.max(1, Math.ceil(w / 200))} min read`; })()}
          </p>
        )}

        {preview ? (
          <div className="min-h-[50vh] rounded-2xl border border-line p-5">
            {content.trim() ? <Markdown text={content} sources={[]} /> : <p className="text-muted">Nothing to preview yet.</p>}
          </div>
        ) : (
          <textarea ref={area} dir="auto" value={content} aria-label="Note" placeholder="Write your notes in markdown…" maxLength={100000}
            onChange={(e) => { setContent(e.target.value); edit({ content: e.target.value }); }}
            onSelect={(e) => setSel([e.currentTarget.selectionStart, e.currentTarget.selectionEnd])}
            className="min-h-[60vh] w-full resize-y rounded-2xl border border-line bg-transparent p-5 leading-relaxed outline-none focus:border-white/40" />
        )}
      </div>
    </div>
  );
}
