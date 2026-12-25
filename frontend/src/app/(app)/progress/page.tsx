"use client";

import { Flame } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, type Progress } from "@/lib/api";

const day = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });

export default function ProgressPage() {
  const [p, setP] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<Progress>("/progress").then((r) => alive && setP(r)).catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, []);

  if (error) return <Page title="Progress"><ErrorBox>{error}</ErrorBox></Page>;
  if (!p) return <Page title="Progress"><Spinner /></Page>;

  const total = (a: Progress["activity"][number]) => a.reviews + a.quizzes + a.questions;
  const peak = Math.max(1, ...p.activity.map(total));
  const { streak, flashcards: f, quizzes: q } = p;

  return (
    <Page title="Progress" wide>
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <div className={card}>
          <p className="flex items-center gap-2 text-sm text-muted"><Flame className={`size-4 ${streak.studied_today ? "text-orange-400" : ""}`} /> Study streak</p>
          <p className="mt-1 text-3xl font-semibold">{streak.current_days} <span className="text-base font-normal text-muted">day{streak.current_days === 1 ? "" : "s"}</span></p>
          <p className="mt-1 text-xs text-muted">
            {streak.studied_today ? "You studied today." : streak.current_days > 0 ? "Study today to keep it going." : "Study today to start a streak."} Longest: {streak.longest_days}
          </p>
        </div>
        <div className={card}>
          <p className="text-sm text-muted">Flashcards due</p>
          <p className="mt-1 text-3xl font-semibold">{f.due}</p>
          <p className="mt-1 text-xs text-muted">
            {f.cards} cards · {f.reviewed_today} reviewed today{f.retention_30d !== null ? ` · ${Math.round(f.retention_30d * 100)}% recalled (30 days)` : ""}
          </p>
          {f.due > 0 && <Link href="/flashcards/study" className="mt-2 inline-block text-sm underline">Study now</Link>}
        </div>
        <div className={card}>
          <p className="text-sm text-muted">Quizzes (30 days)</p>
          <p className="mt-1 text-3xl font-semibold">{q.average_percent_30d !== null ? `${q.average_percent_30d}%` : "–"}</p>
          <p className="mt-1 text-xs text-muted">{q.attempts_30d} attempt{q.attempts_30d === 1 ? "" : "s"} · {p.documents_ready} document{p.documents_ready === 1 ? "" : "s"} ready</p>
        </div>
      </div>

      <section className={`${card} mb-6`}>
        <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Last 4 weeks</h2>
        <ol className="grid max-w-sm grid-cols-7 gap-1.5" aria-label="Daily activity">
          {p.activity.map((a) => {
            const t = total(a);
            return (
              <li key={a.date} title={`${day(a.date)}: ${a.questions} questions, ${a.reviews} card reviews, ${a.quizzes} quizzes`}
                aria-label={`${day(a.date)}: ${t} activities`}
                className="aspect-square rounded-md border border-line"
                style={{ backgroundColor: t === 0 ? "transparent" : `rgba(110, 231, 183, ${0.2 + 0.8 * (t / peak)})` }} />
            );
          })}
        </ol>
        <p className="mt-2 text-xs text-muted">Each square is a day (UTC), oldest first. Questions asked, cards reviewed and quizzes taken all count.</p>
      </section>

      <section>
        <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Topics to revise</h2>
        {q.weak_topics.length === 0 ? (
          <p className="text-sm text-muted">Nothing flagged. Take a quiz and the topics you miss will show up here.</p>
        ) : (
          <ul className="space-y-2">
            {q.weak_topics.map((t) => (
              <li key={t.topic} className="flex items-center justify-between rounded-xl border border-line px-4 py-2 text-sm">
                <span dir="auto">{t.topic}</span>
                <span className="text-red-300">{Math.round(t.accuracy * 100)}% ({t.correct}/{t.total})</span>
              </li>
            ))}
          </ul>
        )}
        <Link href="/quiz" className="mt-3 inline-flex items-center text-sm underline pointer-coarse:min-h-11">Take a quiz</Link>
      </section>
    </Page>
  );
}
