"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, type QuizAnalytics, type QuizAnalyticsTopic } from "@/lib/api";

const trendArrow = (t: string) => t === "improving" ? "↑" : t === "declining" ? "↓" : "→";
const trendColor = (t: string) => t === "improving" ? "text-emerald-400" : t === "declining" ? "text-red-400" : "text-muted";
const barColor = (score: number) => score >= 80 ? "bg-emerald-400" : score >= 50 ? "bg-amber-400" : "bg-red-400";

export default function QuizAnalyticsPage() {
  const [data, setData] = useState<QuizAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<QuizAnalytics>("/quizzes/analytics")
      .then((r) => alive && setData(r))
      .catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, []);

  if (error) return <Page title="Quiz Analytics"><ErrorBox>{error}</ErrorBox></Page>;
  if (!data) return <Page title="Quiz Analytics"><Spinner /></Page>;

  if (data.attempts_total === 0) {
    return (
      <Page title="Quiz Analytics">
        <p className="text-sm text-muted">No quiz attempts yet. <Link href="/quiz" className="underline">Take a quiz</Link> to see your analytics.</p>
      </Page>
    );
  }

  const last20 = data.scores_over_time.slice(-20);
  const maxScore = Math.max(1, ...last20.map((s) => s.score));

  return (
    <Page title="Quiz Analytics" wide>
      {/* Summary cards */}
      <div className="mb-6 grid gap-4 sm:grid-cols-4">
        <div className={card}>
          <p className="text-sm text-muted">Total attempts</p>
          <p className="mt-1 text-3xl font-semibold">{data.attempts_total}</p>
        </div>
        <div className={card}>
          <p className="text-sm text-muted">Average score</p>
          <p className="mt-1 text-3xl font-semibold">{data.average_score}%</p>
        </div>
        <div className={card}>
          <p className="text-sm text-muted">Best score</p>
          <p className="mt-1 text-3xl font-semibold">{data.best_score}%</p>
        </div>
        <div className={card}>
          <p className="text-sm text-muted">Current streak</p>
          <p className="mt-1 text-3xl font-semibold">{data.recent_streaks.current_correct} <span className="text-base font-normal text-muted">correct</span></p>
          <p className="mt-1 text-xs text-muted">Best: {data.recent_streaks.best_correct}</p>
        </div>
      </div>

      {/* Score trend chart */}
      <section className={`${card} mb-6`}>
        <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Score trend (last 20)</h2>
        <div className="flex items-end gap-1" style={{ height: 120 }} aria-label="Score bar chart">
          {last20.map((s, i) => (
            <div key={i} className="group relative flex-1" style={{ height: "100%" }}>
              <div
                className={`absolute bottom-0 w-full rounded-sm ${barColor(s.score)} transition-all group-hover:opacity-80`}
                style={{ height: `${(s.score / maxScore) * 100}%`, minHeight: 2 }}
                title={`${s.quiz_title} — ${s.score}% (${s.date})`}
              />
            </div>
          ))}
        </div>
        <p className="mt-2 text-xs text-muted">Each bar is one attempt. <span className="text-emerald-400">■</span> 80%+ <span className="text-amber-400">■</span> 50–79% <span className="text-red-400">■</span> &lt;50%</p>
      </section>

      {/* Difficulty breakdown */}
      {Object.keys(data.by_difficulty).length > 0 && (
        <section className="mb-6">
          <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">By difficulty</h2>
          <div className="grid gap-4 sm:grid-cols-3">
            {(["easy", "medium", "hard"] as const).map((d) => {
              const bucket = data.by_difficulty[d];
              if (!bucket) return null;
              return (
                <div key={d} className={card}>
                  <p className="text-sm capitalize text-muted">{d}</p>
                  <p className="mt-1 text-2xl font-semibold">{bucket.avg_score}%</p>
                  <p className="mt-1 text-xs text-muted">{bucket.attempts} attempt{bucket.attempts === 1 ? "" : "s"}</p>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Topic performance */}
      {data.by_topic.length > 0 && (
        <section>
          <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Topic performance</h2>
          <div className="overflow-x-auto rounded-2xl border border-line">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
                  <th className="px-4 py-3">Topic</th>
                  <th className="px-4 py-3">Accuracy</th>
                  <th className="px-4 py-3">Correct / Total</th>
                  <th className="px-4 py-3">Trend</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.by_topic.map((t: QuizAnalyticsTopic) => (
                  <tr key={t.topic} className="hover:bg-white/5">
                    <td className="px-4 py-3" dir="auto">{t.topic}</td>
                    <td className="px-4 py-3">{Math.round(t.accuracy * 100)}%</td>
                    <td className="px-4 py-3 text-muted">{t.correct}/{t.total}</td>
                    <td className={`px-4 py-3 ${trendColor(t.trend)}`}>{trendArrow(t.trend)} {t.trend}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="mt-6">
        <Link href="/quiz" className="text-sm underline">← Back to quizzes</Link>
      </div>
    </Page>
  );
}
