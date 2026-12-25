"use client";

import { Loader2, ScrollText } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useBackgroundJob } from "@/components/AppContext";
import { BackgroundHint, btnPrimary, card, DocPicker, ErrorBox, errorMessage, Field, LEVEL_OPTIONS, Page, Select, Spinner, when } from "@/components/ui";
import { api, type Level, type Summary, type SummaryItem, type SummaryKind } from "@/lib/api";

const KINDS: { value: SummaryKind; label: string }[] = [
  { value: "brief", label: "Brief: the key ideas in a few bullets" },
  { value: "detailed", label: "Detailed: sections that follow your material" },
  { value: "study_guide", label: "Study guide: concepts, terms, facts, self-check questions" },
  { value: "mind_map", label: "Mind map: a branching overview you can fold" },
  { value: "audio", label: "Audio overview: two hosts talk it through, to listen to" },
  { value: "predicted", label: "Predicted exam questions with model answers" },
  { value: "past_paper", label: "Past papers: which questions and topics keep coming up" },
];
const KIND_LABEL: Record<SummaryKind, string> = { brief: "Brief", detailed: "Detailed", study_guide: "Study guide", guide: "Deep guide", past_paper: "Past papers", mind_map: "Mind map", audio: "Audio overview", predicted: "Predicted questions" };

export default function SummariesPage() {
  const router = useRouter();
  const { busy, run } = useBackgroundJob();
  const [items, setItems] = useState<SummaryItem[] | null>(null);
  const [docs, setDocs] = useState<string[]>([]);
  const [kind, setKind] = useState<SummaryKind>("brief");
  const [level, setLevel] = useState<Level | "">("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<SummaryItem[]>("/summaries").then((r) => alive && setItems(r)).catch((e) => alive && (setItems([]), setError(errorMessage(e))));
    return () => { alive = false; };
  }, []);

  function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    run({
      label: kind === "audio" || kind === "predicted" ? KIND_LABEL[kind] : `${KIND_LABEL[kind]} summary`,
      work: () => api<Summary>("/summaries", {
        method: "POST",
        body: JSON.stringify({ kind, document_ids: docs.length ? docs : null, level: level || null }),
      }),
      href: (s) => `/summaries/${s.id}`,
      onDone: (s) => router.push(`/summaries/${s.id}`),
      onError: setError,
    });
  }

  return (
    <Page title="Summaries">
      {error && <ErrorBox>{error}</ErrorBox>}
      <form onSubmit={create} className={`${card} mb-8 space-y-4`}>
        <Field label="Type"><Select value={kind} onChange={setKind} options={KINDS} /></Field>
        <Field label="Level"><Select value={level} onChange={setLevel} options={LEVEL_OPTIONS} /></Field>
        <DocPicker value={docs} onChange={setDocs} />
        <button disabled={busy} className={btnPrimary}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : <ScrollText className="size-4" />}
          {busy ? "Summarizing…" : "Summarize"}
        </button>
        <p className="text-xs text-muted">
          {busy ? <BackgroundHint /> : "Asking again for the same documents and options reuses the saved summary."}
        </p>
      </form>

      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Saved summaries</h2>
      {items === null ? <Spinner /> : items.length === 0 ? (
        <p className="text-sm text-muted">Nothing yet. Your summaries are saved here.</p>
      ) : (
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {items.map((s) => (
            <li key={s.id}>
              <Link href={`/summaries/${s.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-white/5">
                <span className="truncate">{s.title}</span>
                <span className="shrink-0 text-xs text-muted">{KIND_LABEL[s.kind]} · {when(s.created_at)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}
