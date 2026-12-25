"use client";

import { Flame, Clock, CalendarDays } from "lucide-react";
import { useEffect, useState } from "react";
import { Heatmap } from "@/components/Heatmap";
import { card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { api, type StudyStats } from "@/lib/api";

const ACTIVITY_COLORS: Record<string, string> = {
  quiz: "bg-violet-500",
  flashcards: "bg-sky-500",
  notes: "bg-emerald-500",
  focus: "bg-amber-500",
};

const ACTIVITY_LABELS: Record<string, string> = {
  quiz: "Quizzes",
  flashcards: "Flashcards",
  notes: "Notes",
  focus: "Focus",
};

function dayLabel(iso: string) {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "short", timeZone: "UTC" });
}

function fmtMin(m: number): string {
  if (m <= 0) return "0m";
  if (m < 1) return "<1m";
  const whole = Math.round(m); // round first, or 119.7 reads "1h 60m"
  if (whole >= 60) return `${Math.floor(whole / 60)}h ${whole % 60}m`;
  return `${Number(m.toFixed(1))}m`;
}

export default function StatsPage() {
  const [stats, setStats] = useState<StudyStats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api<StudyStats>("/study-sessions/stats")
      .then((r) => alive && setStats(r))
      .catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, []);

  if (error) return <Page title="Study Stats"><ErrorBox>{error}</ErrorBox></Page>;
  if (!stats) return <Page title="Study Stats"><Spinner /></Page>;

  const activityMax = Math.max(1, ...Object.values(stats.by_activity));
  const dailyMax = Math.max(1, ...stats.daily_breakdown.map((d) => d.minutes));

  return (
    <Page title="Study Stats" wide>
      {/* Summary cards */}
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <div className={card}>
          <p className="flex items-center gap-2 text-sm text-muted"><Clock className="size-4" /> Today</p>
          <p className="mt-1 text-3xl font-semibold">{fmtMin(stats.today_minutes)}</p>
        </div>
        <div className={card}>
          <p className="flex items-center gap-2 text-sm text-muted"><CalendarDays className="size-4" /> This week</p>
          <p className="mt-1 text-3xl font-semibold">{fmtMin(stats.week_minutes)}</p>
        </div>
        <div className={card}>
          <p className="flex items-center gap-2 text-sm text-muted"><Flame className={`size-4 ${stats.streak_days > 0 ? "text-orange-400" : ""}`} /> Streak</p>
          <p className="mt-1 text-3xl font-semibold">{stats.streak_days} <span className="text-base font-normal text-muted">day{stats.streak_days === 1 ? "" : "s"}</span></p>
        </div>
      </div>

      {/* Activity breakdown */}
      <section className={`${card} mb-6`}>
        <h2 className="mb-4 text-sm font-medium uppercase tracking-wide text-muted">This week by activity</h2>
        {Object.keys(stats.by_activity).length === 0 ? (
          <p className="text-sm text-muted">No sessions this week yet.</p>
        ) : (
          <div className="space-y-3">
            {Object.entries(stats.by_activity).map(([type, minutes]) => (
              <div key={type}>
                <div className="mb-1 flex items-center justify-between text-sm">
                  <span>{ACTIVITY_LABELS[type] ?? type}</span>
                  <span className="text-muted">{fmtMin(minutes)}</span>
                </div>
                <div className="h-3 w-full rounded-full bg-surface">
                  <div
                    className={`h-3 rounded-full ${ACTIVITY_COLORS[type] ?? "bg-gray-500"}`}
                    style={{ width: `${Math.round((minutes / activityMax) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Daily chart */}
      <section className={card}>
        <h2 className="mb-4 text-sm font-medium uppercase tracking-wide text-muted">Last 7 days</h2>
        <div className="flex items-end justify-between gap-2" style={{ height: 160 }}>
          {stats.daily_breakdown.map((d) => (
            <div key={d.date} className="flex flex-1 flex-col items-center gap-1">
              <span className="text-xs text-muted">{d.minutes > 0 ? fmtMin(d.minutes) : ""}</span>
              <div
                className="w-full rounded-t bg-violet-500"
                style={{ height: dailyMax > 0 ? Math.max(4, (d.minutes / dailyMax) * 140) : 4 }}
              />
              <span className="text-xs text-muted">{dayLabel(d.date)}</span>
            </div>
          ))}
        </div>
      </section>
      <Heatmap days={stats.heatmap} />
    </Page>
  );
}
