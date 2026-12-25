"use client";

import { ArrowRight, CalendarClock, Flame, Lightbulb, Target } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { btnGhost, btnPrimary, card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, type Coach } from "@/lib/api";

const GOALS = [15, 30, 45, 60, 90, 120];
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
const day = (iso: string, i: number) =>
  i === 0 ? "Today" : new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "short", timeZone: "UTC" });

export default function CoachPage() {
  const [data, setData] = useState<Coach | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<Coach>("/coach").then((r) => alive && setData(r)).catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, []);

  async function setGoal(minutes: number) {
    setError(null);
    try {
      await api("/coach/goal", { method: "PUT", body: JSON.stringify({ minutes }) });
      setData(await api<Coach>("/coach")); // the streak and the next action depend on the goal
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  if (!data) return <Page title="Coach">{error ? <ErrorBox>{error}</ErrorBox> : <Spinner />}</Page>;
  const { goal, action, exam, forecast, weak_topics } = data;
  const pct = Math.min(100, Math.round((goal.today_minutes / goal.minutes) * 100));
  const most = Math.max(1, ...forecast.map((d) => d.cards));

  return (
    <Page title="Coach">
      {error && <ErrorBox>{error}</ErrorBox>}
      <section className={`${card} mb-6`} aria-labelledby="next">
        <h2 id="next" className="text-sm text-muted">Do this next</h2>
        <p dir="auto" className="mt-1 break-words text-xl font-medium">{action.title}</p>
        <p dir="auto" className="mt-1 text-sm text-muted">{action.why}</p>
        <Link href={action.href} className={`${btnPrimary} mt-4`}>{action.button} <ArrowRight className="size-4" /></Link>
        <p className="mt-5 flex gap-2 border-t border-line pt-4 text-sm text-muted">
          <Lightbulb className="mt-0.5 size-4 shrink-0" />
          <span><span className="text-white">{action.technique.name}.</span> {action.technique.how}</span>
        </p>
      </section>

      <div className="mb-6 grid gap-4 sm:grid-cols-2">
        <section className={card}>
          <h2 className="flex items-center gap-2 text-sm text-muted"><Target className="size-4" /> Today&apos;s goal</h2>
          <p className="mt-1 text-2xl font-semibold">{Math.floor(goal.today_minutes)} <span className="text-base font-normal text-muted">of {goal.minutes} minutes</span></p>
          <div className="mt-3 h-2 rounded-full bg-white/10" role="progressbar" aria-label="Today's goal" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-2 rounded-full bg-violet-500" style={{ width: `${pct}%` }} />
          </div>
          <p className="mt-3 flex items-center gap-2 text-sm text-muted">
            <Flame className="size-4" /> {goal.streak_days ? `Goal met ${plural(goal.streak_days, "day")} in a row` : "Meet your goal today to start a streak"}
          </p>
          <label className="mt-3 flex items-center gap-2 text-sm text-muted">
            Daily goal
            <select value={goal.minutes} onChange={(e) => void setGoal(Number(e.target.value))}
              className="rounded-xl border border-line bg-surface px-3 py-1.5 text-white pointer-coarse:min-h-11">
              {[...new Set([...GOALS, goal.minutes])].sort((a, b) => a - b).map((m) => <option key={m} value={m}>{m} minutes</option>)}
            </select>
          </label>
        </section>
        <section className={card}>
          <h2 className="flex items-center gap-2 text-sm text-muted"><CalendarClock className="size-4" /> Next exam</h2>
          {exam ? (
            <>
              <p className="mt-1 text-2xl font-semibold">{exam.days_left === 0 ? "Today" : plural(exam.days_left, "day")}</p>
              <Link href={`/plans/${exam.plan_id}`} dir="auto" className="mt-1 block truncate text-sm underline">{exam.title}</Link>
            </>
          ) : (
            <>
              <p className="mt-1 text-sm text-muted">No exam date yet. A study plan splits the work into days.</p>
              <Link href="/plans" className={`${btnGhost} mt-3`}>Make a study plan</Link>
            </>
          )}
          {weak_topics.length > 0 && (
            <>
              <h3 className="mt-5 text-sm text-muted">Weakest topics</h3>
              <ul className="mt-1 space-y-1 text-sm">
                {weak_topics.map((t) => (
                  <li key={t.topic} className="flex justify-between gap-3"><span dir="auto" className="truncate">{t.topic}</span><span className="text-muted">{Math.round(t.accuracy * 100)}% right</span></li>
                ))}
              </ul>
            </>
          )}
        </section>
      </div>

      <section className={card}>
        <h2 className="mb-4 text-sm text-muted">Flashcards due in the next 7 days</h2>
        {forecast.every((d) => d.cards === 0) ? <p className="text-sm text-muted">Nothing is due this week.</p> : (
          <ol className="flex items-end gap-2">
            {forecast.map((d, i) => (
              <li key={d.date} title={`${d.date}: ${plural(d.cards, "card")}`} className="flex flex-1 flex-col items-center gap-1 text-xs text-muted">
                <span className="text-white">{d.cards}</span>
                <span aria-hidden className="w-full max-w-10 rounded-t bg-violet-500" style={{ height: d.cards ? Math.max(3, (d.cards / most) * 96) : 1 }} />
                <span>{day(d.date, i)}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
    </Page>
  );
}
