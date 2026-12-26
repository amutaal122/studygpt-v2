"use client";

import { Bell, BellOff, Pause, Play, RotateCcw, Timer } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { btnPrimary, btnGhost, card, ErrorBox, errorMessage, Page } from "@/components/ui";
import { api, logStudySession, type FocusSession, type FocusStats, type PlanDay, type Plan } from "@/lib/api";
import {
  DEFAULT_CONFIG, fmt, initialState, nextPhase, notify, phaseLabel, phaseMinutes,
  requestNotificationPermission, type PomodoroConfig, type PomodoroState,
} from "@/lib/pomodoro";
import { secondsLeft as secondsUntil } from "@/lib/quizTimer";

const PRESETS = [
  { label: "25 min", minutes: 25 },
  { label: "50 min", minutes: 50 },
  { label: "90 min", minutes: 90 },
];

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

type Mode = "single" | "pomodoro";

export default function FocusPage() {
  const [mode, setMode] = useState<Mode>("single");

  // single timer
  const [preset, setPreset] = useState(0);
  const [singleSeconds, setSingleSeconds] = useState(PRESETS[0].minutes * 60);
  const [singleRunning, setSingleRunning] = useState(false);
  const [singleDone, setSingleDone] = useState(false);

  // pomodoro
  const [config] = useState<PomodoroConfig>(DEFAULT_CONFIG);
  const [pomo, setPomo] = useState<PomodoroState>(initialState());

  // shared
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState<FocusStats | null>(null);
  const [history, setHistory] = useState<FocusSession[] | null>(null);
  const [todayTasks, setTodayTasks] = useState<PlanDay | null>(null);
  const [planId, setPlanId] = useState<string | null>(null);
  const [notificationsOn, setNotificationsOn] = useState(() => typeof Notification !== "undefined" && Notification.permission === "granted");
  // When the running timer ends. The time left is read from the clock, so it cannot drift in a background
  // tab, and it is still right after the page has been hidden. null while paused or stopped.
  const deadline = useRef<number | null>(null);

  useEffect(() => {
    api<FocusStats>("/focus/stats").then(setStats).catch(() => {});
    api<FocusSession[]>("/focus/history").then(setHistory).catch(() => {});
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

  const refreshStats = useCallback(() => {
    api<FocusStats>("/focus/stats").then(setStats).catch(() => {});
    api<FocusSession[]>("/focus/history").then(setHistory).catch(() => {});
  }, []);

  const logSession = useCallback((minutes: number, label: string) => {
    api<FocusSession>("/focus", {
      method: "POST",
      body: JSON.stringify({ minutes, label, plan_id: planId, task_id: null }),
    }).then(() => { logStudySession("focus", minutes * 60, { label }); refreshStats(); }).catch((e) => setError(errorMessage(e)));
  }, [planId, refreshStats]);

  // ---- single timer ----
  const singleStart = useCallback(() => {
    if (singleDone) return;
    deadline.current = Date.now() + singleSeconds * 1000;
    setSingleRunning(true);
    setError(null);
  }, [singleDone, singleSeconds]);

  const singleStop = useCallback(() => {
    if (deadline.current !== null) setSingleSeconds(secondsUntil(deadline.current, Date.now()));
    deadline.current = null;
    setSingleRunning(false);
  }, []);

  const singleReset = useCallback(() => {
    deadline.current = null;
    setSingleRunning(false);
    setSingleDone(false);
    setSingleSeconds(PRESETS[preset].minutes * 60);
  }, [preset]);

  // Runs again when a hidden page is shown, and catches up from the deadline.
  useEffect(() => {
    if (!singleRunning) return;
    const tick = () => {
      if (deadline.current === null) return;
      const left = secondsUntil(deadline.current, Date.now());
      setSingleSeconds(left);
      if (left > 0) return;
      deadline.current = null; // finished: log it here, once
      setSingleRunning(false);
      setSingleDone(true);
      const { minutes } = PRESETS[preset]; // pauses are not counted: a finished timer ran for exactly this long
      logSession(minutes, `${minutes}-min focus`);
      notify("Focus session complete!", `You focused for ${plural(minutes, "minute")}.`);
    };
    tick();
    const t = setInterval(tick, 500);
    return () => clearInterval(t);
  }, [singleRunning, preset, logSession]);

  // ---- pomodoro ----
  const pomoStart = useCallback(() => {
    deadline.current = Date.now() + pomo.secondsLeft * 1000;
    setPomo((p) => ({ ...p, running: true }));
    setError(null);
  }, [pomo.secondsLeft]);

  const pomoStop = useCallback(() => {
    const end = deadline.current;
    deadline.current = null;
    setPomo((p) => ({ ...p, running: false, secondsLeft: end === null ? p.secondsLeft : secondsUntil(end, Date.now()) }));
  }, []);

  const pomoReset = useCallback(() => { deadline.current = null; setPomo(initialState(config)); }, [config]);

  useEffect(() => {
    if (!pomo.running) return;
    const tick = () => {
      if (deadline.current === null) return;
      const left = secondsUntil(deadline.current, Date.now());
      if (left > 0) {
        setPomo((p) => (p.secondsLeft === left ? p : { ...p, secondsLeft: left }));
        return;
      }
      deadline.current = null;
      const next = nextPhase(pomo, config);
      setPomo(next);
      if (pomo.phase === "work") {
        logSession(config.workMinutes, `Pomodoro #${pomo.round}`);
        if (next.done) {
          notify("Pomodoro complete! 🎉", `All ${config.roundsBeforeLongBreak} rounds done.`);
        } else {
          notify("Break time! ☕", `${phaseLabel(next.phase)}: ${phaseMinutes(next.phase, config)} minutes.`);
        }
      } else {
        notify("Back to work! 💪", `Round ${next.round} of ${config.roundsBeforeLongBreak}`);
      }
    };
    tick();
    const t = setInterval(tick, 500);
    return () => clearInterval(t);
  }, [pomo, config, logSession]);

  // Auto-start the next phase after 2 seconds
  useEffect(() => {
    if (mode !== "pomodoro" || pomo.done || pomo.running) return;
    const full = phaseMinutes(pomo.phase, config) * 60;
    if (pomo.secondsLeft !== full) return; // only auto-start at the beginning of a fresh phase
    // Don't auto-start the very first work phase (round 1, work, not running)
    if (pomo.phase === "work" && pomo.round === 1) return;
    const t = setTimeout(pomoStart, 2000);
    return () => clearTimeout(t);
  }, [mode, pomo.phase, pomo.done, pomo.running, pomo.secondsLeft, pomo.round, config, pomoStart]);

  const switchMode = (m: Mode) => {
    deadline.current = null;
    setSingleRunning(false); setSingleDone(false); setSingleSeconds(PRESETS[preset].minutes * 60);
    setPomo(initialState(config));
    setMode(m);
  };

  const handleNotifications = async () => {
    const ok = await requestNotificationPermission();
    setNotificationsOn(ok);
  };

  // Warn before leaving while timer is running
  useEffect(() => {
    const active = singleRunning || pomo.running;
    if (!active) return;
    const handler = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [singleRunning, pomo.running]);

  // derived
  const isRunning = mode === "single" ? singleRunning : pomo.running;
  const isDone = mode === "single" ? singleDone : pomo.done;
  const secondsLeft = mode === "single" ? singleSeconds : pomo.secondsLeft;
  const totalSeconds = mode === "single" ? PRESETS[preset].minutes * 60 : phaseMinutes(pomo.phase, config) * 60;
  const pct = ((totalSeconds - secondsLeft) / totalSeconds) * 100;
  const radius = 120;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - pct / 100);
  const ringColor = mode === "pomodoro"
    ? pomo.phase === "work" ? "stroke-white" : pomo.phase === "break" ? "stroke-green-400" : "stroke-blue-400"
    : "stroke-white";

  return (
    <Page title="Focus timer">
      {error && <ErrorBox>{error}</ErrorBox>}

      {/* Mode toggle */}
      <div className="mb-6 flex items-center justify-center gap-2">
        <button onClick={() => switchMode("single")}
          className={`rounded-full px-4 py-1.5 text-sm font-medium transition pointer-coarse:min-h-11 ${mode === "single" ? "bg-white text-black" : "bg-white/10 hover:bg-white/20"}`}>
          <Timer className="mr-1 inline size-3.5" /> Single
        </button>
        <button onClick={() => switchMode("pomodoro")}
          className={`rounded-full px-4 py-1.5 text-sm font-medium transition pointer-coarse:min-h-11 ${mode === "pomodoro" ? "bg-white text-black" : "bg-white/10 hover:bg-white/20"}`}>
          🍅 Pomodoro
        </button>
        <button onClick={handleNotifications} title={notificationsOn ? "Notifications on" : "Enable notifications"}
          className="rounded-full p-2 text-muted hover:bg-white/10 hover:text-white pointer-coarse:p-3">
          {notificationsOn ? <Bell className="size-4 text-green-400" /> : <BellOff className="size-4" />}
        </button>
      </div>

      <div className="flex flex-col items-center gap-6">
        {/* Preset selector — single mode only */}
        {mode === "single" && !isRunning && !isDone && (
          <div className="flex gap-2">
            {PRESETS.map((p, i) => (
              <button key={p.minutes} onClick={() => { setPreset(i); setSingleSeconds(p.minutes * 60); }}
                className={`rounded-full px-4 py-1.5 text-sm font-medium transition pointer-coarse:min-h-11 ${i === preset ? "bg-white text-black" : "bg-white/10 hover:bg-white/20"}`}>{p.label}</button>
            ))}
          </div>
        )}

        {/* Pomodoro phase indicator */}
        {mode === "pomodoro" && !isDone && (
          <div className="text-center">
            <p className={`text-sm font-medium uppercase tracking-wide ${pomo.phase === "work" ? "text-white" : "text-green-400"}`}>
              {phaseLabel(pomo.phase)}
            </p>
            <p className="mt-1 text-xs text-muted">
              Round {pomo.round} of {pomo.totalRounds}
              {pomo.phase !== "work" && " · next up: work"}
            </p>
          </div>
        )}

        {/* Timer ring */}
        <div className="relative flex items-center justify-center">
          <svg width="280" height="280" className="-rotate-90">
            <circle cx="140" cy="140" r={radius} fill="none" stroke="rgba(255,255,255,0.1)" strokeWidth="8" />
            <circle cx="140" cy="140" r={radius} fill="none" strokeWidth="8"
              strokeDasharray={circumference} strokeDashoffset={dashOffset} strokeLinecap="round"
              className={`transition-[stroke-dashoffset] duration-1000 ease-linear ${ringColor}`} />
          </svg>
          <span className="absolute text-5xl font-light tabular-nums">{fmt(secondsLeft)}</span>
        </div>

        {/* Controls */}
        <div className="flex gap-3">
          {!isRunning && !isDone && (
            <button onClick={mode === "single" ? singleStart : pomoStart} className={btnPrimary}>
              <Play className="size-4" /> Start
            </button>
          )}
          {isRunning && (
            <button onClick={mode === "single" ? singleStop : pomoStop} className={btnPrimary}>
              <Pause className="size-4" /> Pause
            </button>
          )}
          {(isRunning || isDone) && (
            <button onClick={mode === "single" ? singleReset : pomoReset} className={btnGhost}>
              <RotateCcw className="size-4" /> Reset
            </button>
          )}
        </div>

        {singleDone && mode === "single" && <p className="text-lg font-medium text-green-400">Session complete! Well done.</p>}
        {pomo.done && mode === "pomodoro" && (
          <div className="text-center">
            <p className="text-lg font-medium text-green-400">🍅 All {config.roundsBeforeLongBreak} rounds complete!</p>
            <p className="text-sm text-muted">You focused for {config.roundsBeforeLongBreak * config.workMinutes} minutes total.</p>
          </div>
        )}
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
