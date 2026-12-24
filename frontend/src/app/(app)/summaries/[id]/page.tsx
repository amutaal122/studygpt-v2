"use client";

import { ArrowLeft, Check, Copy, Download, FileText, Printer, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { AudioOverview } from "@/components/AudioOverview";
import { Markdown } from "@/components/Markdown";
import { MindMap } from "@/components/MindMap";
import { ShareButton } from "@/components/ShareButton";
import { SpeakButton } from "@/components/SpeakButton";
import { downloadText, fileName } from "@/lib/download";
import { parseMindMap } from "@/lib/mindmap";
import { btnGhost, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, type Summary } from "@/lib/api";

export default function SummaryPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [s, setS] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [outline, setOutline] = useState(false);

  useEffect(() => {
    let alive = true;
    api<Summary>(`/summaries/${id}`).then((r) => alive && setS(r)).catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, [id]);

  async function remove() {
    if (!window.confirm("Delete this summary?")) return;
    try {
      await api(`/summaries/${id}`, { method: "DELETE" });
      router.replace("/summaries");
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function copy() {
    if (!s) return;
    try {
      await navigator.clipboard.writeText(s.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setError("Could not copy. Select the text and copy it manually.");
    }
  }

  const mapNodes = useMemo(() => (s?.kind === "mind_map" ? parseMindMap(s.content) : []), [s]);
  const sampled = s && s.coverage.sections_used < s.coverage.sections_total;

  return (
    <Page title={s?.title ?? "Summary"} action={
      s && (
        <div className="flex flex-wrap gap-2 print:hidden" role="toolbar" aria-label="Summary actions">
          {s.kind !== "audio" && <SpeakButton text={s.content} className={btnGhost} label="Listen" />}
          <button onClick={() => downloadText(fileName(s.title, "md"), `# ${s.title}\n\n${s.content}\n`)} aria-label="Download as Markdown" title="Download (.md)" className={btnGhost}><Download className="size-4" /></button>
          <button onClick={() => window.print()} aria-label="Print or save as PDF" title="Print / save as PDF" className={btnGhost}><Printer className="size-4" /></button>
          <ShareButton kind="summary" itemId={id} />
          <button onClick={copy} aria-label={copied ? "Copied" : "Copy"} className={btnGhost}>{copied ? <Check className="size-4" /> : <Copy className="size-4" />}<span className="hidden sm:inline">{copied ? "Copied" : "Copy"}</span></button>
          <button onClick={remove} aria-label="Delete summary" className={btnGhost}><Trash2 className="size-4" /></button>
        </div>
      )
    }>
      <Link href="/summaries" className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-white pointer-coarse:min-h-11"><ArrowLeft className="size-4" /> All summaries</Link>
      {error && <ErrorBox>{error}</ErrorBox>}
      {!s && !error && <Spinner />}
      {s && (
        <>
          {sampled && (
            <p className="mb-4 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
              This is a long document, so the summary covers {s.coverage.sections_used} of {s.coverage.sections_total} sections, spread evenly through it.
              Use chat for details it skipped.
            </p>
          )}
          {s.kind === "mind_map" && mapNodes.length > 0 && (
            <>
              <MindMap nodes={mapNodes} sources={s.sources} />
              <button onClick={() => setOutline((o) => !o)} aria-pressed={outline} className="mt-3 text-sm text-muted underline hover:text-white pointer-coarse:min-h-11">
                {outline ? "Hide outline" : "Show as outline"}
              </button>
            </>
          )}
          {s.kind === "audio" && <AudioOverview content={s.content} sources={s.sources} />}
          {s.kind !== "audio" && (s.kind !== "mind_map" || mapNodes.length === 0 || outline) && <Markdown text={s.content} sources={s.sources} />}
          {s.sources.length > 0 && (
            <ul className="mt-8 flex flex-wrap gap-2 border-t border-line pt-4" aria-label="Sources">
              {s.sources.map((x) => (
                <li key={x.n} className="flex items-center gap-1.5 rounded-xl border border-line px-2.5 py-1.5 text-xs">
                  <FileText className="size-3.5 text-muted" /> <span className="font-medium">[{x.n}]</span>
                  <span className="max-w-56 truncate">{x.filename}{x.page ? ` · p.${x.page}` : ""}{x.heading ? ` · ${x.heading}` : ""}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Page>
  );
}
