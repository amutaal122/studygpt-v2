"use client";

import { Pause, Play, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { btnPrimary, btnGhost, card, ErrorBox, errorMessage, Page } from "@/components/ui";
import { api, type FocusSession, type FocusStats, type PlanDay, type Plan } from "@/lib/api";

const PRESETS = [
  { label: "25 min", minutes: 25 },
  { label: "50 min", minutes: 50 },
  { label: "90 min", minutes: 90 },
];

const fmt = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

export default function FocusPage() {
  const [preset, setPreset] = useState(0);
  const [secondsLeft, setSecondsLeft] = useState(PRESETS[0].minutes * 60);
  const [running, setRunning] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState<FocusStats | null>(null);
  const [history, setHistory] = useState<FocusSession[] | null>(null);
  const [todayTasks, setTodayTasks] = useState<PlanDay | null>(null);
  const [planId, setPlanId] = useState<string | null>(null);
  const startedAt = useRef<number>(0);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const totalMinutes = PRESETS[preset].minutes;

  // Load stats, history, and today's plan tasks
  useEffect(() => {
    api<FocusStats>("/focus/stats").then(setStats).catch(() => {});
    api<FocusSession[]>("/focus/history").then(setHistory).catch(() => {});
    // Find today's plan tasks from the first active plan
    api<Plan[]>("/plans").then((plans) => {
      for (const p of plans) {
        if (p.days_left > 0) {
          api<Plan>(`/plans/${p.id}`).then((full) => {
            const day = full.days.find((d) => d.date === full.today);
            if (day) { setTodayTasks(day); setPlanId(full.id); }
          }).catch(() => {});
          break;
        }
      }
    }).catch(() => {});
  }, []);

  const stop = useCallback(() => {
    if (intervalRef.current) clearInterval(intervalRef.current);
    intervalRef.current = null;
    setRunning(false);
  }, []);

  const start = useCallback(() => {
    if (done) return;
    startedAt.current = Date.now();
    setRunning(true);
    setError(null);
    intervalRef.current = setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          if (intervalRef.current) clearInterval(intervalRef.current);
          intervalRef.current = null;
          setRunning(false);
          setDone(true);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
  }, [done]);

  const reset = useCallback(() => {
    stop();
    setDone(false);
    setSecondsLeft(PRESETS[preset].minutes * 60);
  }, [stop, preset]);

  // Log completed session
  useEffect(() => {
    if (!done) return;
    const elapsed = Math.round((Date.now() - startedAt.current) / 60000);
    const minutes = Math.max(1, Math.min(elapsed, totalMinutes));
    api<FocusSession>("/focus", {
      method: "POST",
      body: JSON.stringify({ minutes, label: `${totalMinutes}-min focus`, plan_id: planId, task_id: null }),
    }).then(() => {
      api<FocusStats>("/focus/stats").then(setStats).catch(() => {});
      api<FocusSession[]>("/focus/history").then(setHistory).catch(() => {});
    }).catch((e) => setError(errorMessage(e)));
  }, [done]); // eslint-disable-line react-hooks/exhaustive-deps

  const pct = ((totalMinutes * 60 - secondsLeft) / (totalMinutes * 60)) * 100;
  const radius = 120;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - pct / 100);

  return (
    <Page title="Focus timer">
      {error && <ErrorBox>{error}</ErrorBox>}
      <div className="flex flex-col items-center gap-6">
        {/* Preset selector */}
        {!running && !done && (
          <div className="flex gap-2">
            {PRESETS.map((p, i) => (
              <button key={p.minutes} onClick={() => { setPreset(i); setSecondsLeft(p.minutes * 60); }}
                className={`rounded-full px-4 py-1.5 text-sm font-medium transition pointer-coarse:min-h-11 ${i === preset ? "bg-white text-black" : "bg-white/10 hover:bg-white/20"}`}>{p.label}</button>
            ))}
          </div>
        )}

        {/* Timer ring */}
        <div className="relative flex items-center justify-center">
          <svg width="280" height="280" className="-rotate-90">
            <circle cx="140" cy="140" r={radius} fill="none" stroke="rgba(255,255,255,0.1)" strokeWidth="8" />
            <circle cx="140" cy="140" r={radius} fill="none" stroke="white" strokeWidth="8"
              strokeDasharray={circumference} strokeDashoffset={dashOffset} strokeLinecap="round"
              className="transition-[stroke-dashoffset] duration-1000 ease-linear" />
          </svg>
          <span className="absolute text-5xl font-light tabular-nums">{fmt(secondsLeft)}</span>
        </div>

        {/* Controls */}
        <div className="flex gap-3">
          {!running && !done && (
            <button onClick={start} className={btnPrimary}><Play className="size-4" /> Start</button>
          )}
          {running && (
            <button onClick={stop} className={btnPrimary}><Pause className="size-4" /> Pause</button>
          )}
          {(running || done) && (
            <button onClick={reset} className={btnGhost}><RotateCcw className="size-4" /> Reset</button>
          )}
        </div>

        {done && <p className="text-lg font-medium text-green-400">Session complete! Well done.</p>}
      </div>

      {/* Today's plan tasks */}
      {todayTasks && (
        <div className={`${card} mt-8`}>
          <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Today&apos;s plan</h2>
          <ul className="space-y-1.5">
            {todayTasks.tasks.map((t) => (
              <li key={t.id} className="flex items-center gap-2 text-sm">
                <span className={`size-2 rounded-full ${t.done ? "bg-green-400" : "bg-white/30"}`} />
                <span className={t.done ? "text-muted line-through" : ""}>{t.text}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Stats */}
      {stats && (
        <div className={`${card} mt-4`}>
          <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Focus stats</h2>
          <div className="grid gap-4 sm:grid-cols-3">
            <div><p className="text-2xl font-semibold">{plural(stats.today_minutes, "min")}</p><p className="text-xs text-muted">Today</p></div>
            <div><p className="text-2xl font-semibold">{plural(stats.week.sessions, "session")}</p><p className="text-xs text-muted">This week · {plural(stats.week.minutes, "min")}</p></div>
            <div><p className="text-2xl font-semibold">{plural(stats.month.sessions, "session")}</p><p className="text-xs text-muted">This month · {plural(stats.month.minutes, "min")}</p></div>
          </div>
        </div>
      )}

      {/* History */}
      {history && history.length > 0 && (
        <div className={`${card} mt-4`}>
          <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Recent sessions</h2>
          <ul className="divide-y divide-line">
            {history.slice(0, 10).map((s) => (
              <li key={s.id} className="flex items-center justify-between py-2 text-sm">
                <span>{s.label}</span>
                <span className="text-xs text-muted">{plural(s.minutes, "min")} · {new Date(s.started_at).toLocaleDateString()}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Page>
  );
}
