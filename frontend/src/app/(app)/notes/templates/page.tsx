"use client";

import { FileText } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { btnGhost, btnPrimary, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, type Note, type NoteTemplate } from "@/lib/api";

export default function TemplatesPage() {
  const router = useRouter();
  const [templates, setTemplates] = useState<NoteTemplate[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [selected, setSelected] = useState<NoteTemplate | null>(null);
  const [title, setTitle] = useState("");

  useEffect(() => {
    let alive = true;
    api<NoteTemplate[]>("/notes/templates")
      .then((r) => alive && setTemplates(r))
      .catch((e) => alive && (setTemplates([]), setError(errorMessage(e))));
    return () => { alive = false; };
  }, []);

  function select(tpl: NoteTemplate) {
    setSelected(tpl);
    setTitle(tpl.name);
    setError(null);
  }

  async function create(e?: React.FormEvent) {
    e?.preventDefault();
    const t = title.trim();
    if (!selected || !t || busy) return;
    setBusy(selected.id);
    setError(null);
    try {
      const n = await api<Note>("/notes/from-template", {
        method: "POST",
        body: JSON.stringify({ template_id: selected.id, title: t }),
      });
      setBusy(null); // this page is kept for the way back: leave it ready for the next note
      setSelected(null);
      router.push(`/notes/${n.id}`);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(null);
    }
  }

  return (
    <Page title="Note Templates">
      {error && <ErrorBox>{error}</ErrorBox>}
      {selected && (
        <form onSubmit={create} className="mb-6 flex flex-wrap items-center gap-2 rounded-2xl border border-line p-4">
          <label className="text-sm text-muted" htmlFor="tpl-title">Title for &ldquo;{selected.name}&rdquo;</label>
          <input id="tpl-title" autoFocus dir="auto" value={title} maxLength={400} disabled={busy !== null}
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Escape") setSelected(null); }}
            className="min-w-0 flex-1 rounded-xl border border-line bg-transparent px-3 py-2 text-sm outline-none focus:border-white/40" />
          <button type="submit" disabled={busy !== null || !title.trim()} className={btnPrimary}>{busy ? "Creating…" : "Create"}</button>
          <button type="button" disabled={busy !== null} onClick={() => setSelected(null)} className={btnGhost}>Cancel</button>
        </form>
      )}
      {templates === null ? <Spinner /> : templates.length === 0 ? (
        <p className="text-center text-muted">No templates available.</p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {templates.map((tpl) => (
            <button
              key={tpl.id}
              onClick={() => select(tpl)}
              disabled={busy !== null}
              className={`group rounded-2xl border p-5 text-left transition hover:border-white/20 hover:bg-white/5 disabled:opacity-50 ${selected?.id === tpl.id ? "border-white/40 bg-white/5" : "border-line"}`}
            >
              <div className="mb-2 flex items-center gap-2">
                <FileText className="size-5 text-muted group-hover:text-white" />
                <h3 className="font-semibold">{tpl.name}</h3>
              </div>
              <p className="mb-3 text-sm text-muted">{tpl.description}</p>
              <pre className="max-h-28 overflow-hidden rounded-lg bg-white/5 p-3 text-xs text-muted">
                {tpl.content.slice(0, 200)}
              </pre>
            </button>
          ))}
        </div>
      )}
    </Page>
  );
}
