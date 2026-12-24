"use client";

import { CalendarCheck, Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useBackgroundJob } from "@/components/AppContext";
import { BackgroundHint, btnPrimary, card, DocPicker, ErrorBox, errorMessage, Field, Page, Spinner, when } from "@/components/ui";
import { api, type Plan, type PlanItem } from "@/lib/api";

const input = "w-full rounded-xl border border-line bg-transparent px-3 py-2 text-sm outline-none focus:border-white/40";

const isoDate = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);

export default function PlansPage() {
  const router = useRouter();
  const { busy, run } = useBackgroundJob();
  const [items, setItems] = useState<PlanItem[] | null>(null);
  const [title, setTitle] = useState("");
  const [exam, setExam] = useState("");
  const [minutes, setMinutes] = useState(60);
  const [topics, setTopics] = useState("");
  const [docs, setDocs] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [tomorrow] = useState(() => isoDate(new Date(Date.now() + 86400000)));

  useEffect(() => {
    let alive = true;
    api<PlanItem[]>("/plans").then((r) => alive && setItems(r)).catch((e) => alive && (setItems([]), setError(errorMessage(e))));
    return () => { alive = false; };
  }, []);

  function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const list = topics.split("\n").map((t) => t.trim()).filter(Boolean);
    run({
      label: title.trim() ? `Plan: ${title.trim()}` : "Study plan",
      work: () => api<Plan>("/plans", {
        method: "POST",
        body: JSON.stringify({
          title: title || undefined, exam_date: exam, minutes_per_day: minutes,
          topics: list.length ? list : null, document_ids: docs.length ? docs : null,
        }),
      }),
      href: (p) => `/plans/${p.id}`,
      onDone: (p) => router.push(`/plans/${p.id}`),
      onError: setError,
    });
  }

  return (
    <Page title="Study plans">
      {error && <ErrorBox>{error}</ErrorBox>}
      <form onSubmit={create} className={`${card} mb-8 space-y-4`}>
        <Field label="Name (optional)"><input dir="auto" className={input} value={title} maxLength={200} placeholder="Biology final" onChange={(e) => setTitle(e.target.value)} /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Exam date"><input type="date" required className={input} value={exam} min={tomorrow} onChange={(e) => setExam(e.target.value)} /></Field>
          <Field label="Study time per day (minutes)"><input type="number" className={input} value={minutes} min={15} max={600} step={15} onChange={(e) => setMinutes(Number(e.target.value) || 60)} /></Field>
        </div>
        <Field label="Topics (one per line, or leave empty to find them in your documents)">
          <textarea dir="auto" rows={4} className={input} value={topics} placeholder={"Cell structure\nEnergy metabolism"} onChange={(e) => setTopics(e.target.value)} />
        </Field>
        {!topics.trim() && <DocPicker value={docs} onChange={setDocs} />}
        <button disabled={busy || !exam} className={btnPrimary}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : <CalendarCheck className="size-4" />}
          {busy ? "Planning…" : "Make my plan"}
        </button>
        {busy && <p className="text-xs text-muted"><BackgroundHint /></p>}
      </form>

      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Your plans</h2>
      {items === null ? <Spinner /> : items.length === 0 ? (
        <p className="text-sm text-muted">No plans yet. Pick your exam date and get a day-by-day schedule.</p>
      ) : (
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {items.map((p) => (
            <li key={p.id}>
              <Link href={`/plans/${p.id}`} className="block px-4 py-3 hover:bg-white/5">
                <div className="flex items-center justify-between gap-3">
                  <span dir="auto" className="truncate font-medium">{p.title}</span>
                  <span className="shrink-0 text-xs text-muted">
                    {p.days_left > 0 ? `${p.days_left} day${p.days_left === 1 ? "" : "s"} left` : "Exam passed"} · {when(p.exam_date)}
                  </span>
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/10" aria-label="Progress">
                  <div className="h-full bg-white" style={{ width: `${p.progress.total ? (100 * p.progress.done) / p.progress.total : 0}%` }} />
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}
