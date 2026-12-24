"use client";

import { FileText } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, type Note, type NoteTemplate } from "@/lib/api";

export default function TemplatesPage() {
  const router = useRouter();
  const [templates, setTemplates] = useState<NoteTemplate[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<NoteTemplate[]>("/notes/templates")
      .then((r) => alive && setTemplates(r))
      .catch((e) => alive && (setTemplates([]), setError(errorMessage(e))));
    return () => { alive = false; };
  }, []);

  async function pick(tpl: NoteTemplate) {
    const title = prompt("Note title:", tpl.name);
    if (!title) return;
    setBusy(tpl.id);
    setError(null);
    try {
      const n = await api<Note>("/notes/from-template", {
        method: "POST",
        body: JSON.stringify({ template_id: tpl.id, title }),
      });
      router.push(`/notes/${n.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(null);
    }
  }

  return (
    <Page title="Note Templates">
      {error && <ErrorBox>{error}</ErrorBox>}
      {templates === null ? <Spinner /> : templates.length === 0 ? (
        <p className="text-center text-muted">No templates available.</p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {templates.map((tpl) => (
            <button
              key={tpl.id}
              onClick={() => pick(tpl)}
              disabled={busy === tpl.id}
              className="group rounded-2xl border border-line p-5 text-left transition hover:border-white/20 hover:bg-white/5 disabled:opacity-50"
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
