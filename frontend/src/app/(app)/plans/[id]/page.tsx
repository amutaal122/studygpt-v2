"use client";

import { ArrowLeft, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { btnGhost, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, type Plan } from "@/lib/api";

const dayLabel = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

const HREF: Record<string, string> = { flashcards: "/flashcards", quiz: "/quiz" };

export default function PlanPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<Plan>(`/plans/${id}`).then((r) => alive && setPlan(r)).catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, [id]);

  async function toggle(taskId: string, done: boolean) {
    if (!plan) return;
    setError(null);
    const set = (p: Plan, value: boolean): Plan => {
      const days = p.days.map((d) => ({ ...d, tasks: d.tasks.map((t) => (t.id === taskId ? { ...t, done: value } : t)) }));
      const tasks = days.flatMap((d) => d.tasks);
      return { ...p, days, progress: { done: tasks.filter((t) => t.done).length, total: tasks.length } };
    };
    setPlan(set(plan, done)); // show the tick at once; undo it if saving fails
    try {
      await api<Plan>(`/plans/${id}/tasks/${taskId}`, { method: "PATCH", body: JSON.stringify({ done }) });
    } catch (e) {
      setPlan((p) => (p ? set(p, !done) : p));
      setError(errorMessage(e));
    }
  }

  async function remove() {
    if (!window.confirm("Delete this plan?")) return;
    try {
      await api(`/plans/${id}`, { method: "DELETE" });
      router.replace("/plans");
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  if (!plan) return <Page title="Study plan">{error ? <ErrorBox>{error}</ErrorBox> : <Spinner />}</Page>;
  const pct = plan.progress.total ? Math.round((100 * plan.progress.done) / plan.progress.total) : 0;

  return (
    <Page title={plan.title} action={<button onClick={remove} aria-label="Delete plan" className={btnGhost}><Trash2 className="size-4" /></button>}>
      <Link href="/plans" className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-white pointer-coarse:min-h-11"><ArrowLeft className="size-4" /> All plans</Link>
      {error && <ErrorBox>{error}</ErrorBox>}
      <p className="mb-2 text-sm text-muted">
        {plan.days_left > 0 ? `${plan.days_left} day${plan.days_left === 1 ? "" : "s"} to your exam` : "Your exam date has passed"} · {pct}% done ({plan.progress.done}/{plan.progress.total})
      </p>
      <div className="mb-6 h-2 overflow-hidden rounded-full bg-white/10" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full bg-white" style={{ width: `${pct}%` }} />
      </div>
      <ol className="space-y-3">
        {plan.days.map((d) => {
          const today = d.date === plan.today;
          return (
            <li key={d.date} className={`rounded-2xl border p-4 ${today ? "border-white/60" : "border-line"} ${d.date < plan.today ? "opacity-70" : ""}`}>
              <div className="mb-2 flex items-center justify-between text-sm">
                <span className="font-medium">{dayLabel(d.date)}{today && <span className="ml-2 rounded-full bg-white px-2 py-0.5 text-xs text-black">Today</span>}</span>
                <span className="text-xs text-muted">about {d.minutes} min</span>
              </div>
              <ul className="space-y-0.5">
                {d.tasks.map((t) => (
                  <li key={t.id} className="flex items-center gap-2 text-sm">
                    {/* The whole row is the tap target, so ticking a task is easy on a phone. */}
                    <label htmlFor={`t-${t.id}`} className="flex min-w-0 flex-1 cursor-pointer items-start gap-2.5 rounded-lg py-1.5 pointer-coarse:py-2.5">
                      <input id={`t-${t.id}`} type="checkbox" className="mt-0.5 size-4 shrink-0 pointer-coarse:size-5" checked={t.done} onChange={(e) => toggle(t.id, e.target.checked)} />
                      <span dir="auto" className={t.done ? "text-muted line-through" : ""}>{t.text}</span>
                    </label>
                    {HREF[t.kind] && <Link href={HREF[t.kind]} className="inline-flex shrink-0 items-center justify-center px-2 text-xs text-muted underline hover:text-white pointer-coarse:min-h-11">Open</Link>}
                  </li>
                ))}
              </ul>
            </li>
          );
        })}
      </ol>
    </Page>
  );
}
