/** Pomodoro timer logic — work/break cycles with configurable durations. */

export type Phase = "work" | "break" | "long_break";
export type PomodoroConfig = {
  workMinutes: number;
  breakMinutes: number;
  longBreakMinutes: number;
  roundsBeforeLongBreak: number;
};

export const DEFAULT_CONFIG: PomodoroConfig = {
  workMinutes: 25,
  breakMinutes: 5,
  longBreakMinutes: 15,
  roundsBeforeLongBreak: 4,
};

export type PomodoroState = {
  phase: Phase;
  round: number;          // 1-based, counts work rounds completed
  totalRounds: number;    // rounds before long break
  secondsLeft: number;
  running: boolean;
  done: boolean;          // true after the long break ends
};

export function initialState(config: PomodoroConfig = DEFAULT_CONFIG): PomodoroState {
  return {
    phase: "work",
    round: 1,
    totalRounds: config.roundsBeforeLongBreak,
    secondsLeft: config.workMinutes * 60,
    running: false,
    done: false,
  };
}

/** What comes next when the current phase timer hits zero. */
export function nextPhase(state: PomodoroState, config: PomodoroConfig): PomodoroState {
  if (state.phase === "work") {
    const isLast = state.round >= config.roundsBeforeLongBreak;
    if (isLast) {
      return { ...state, phase: "long_break", secondsLeft: config.longBreakMinutes * 60, running: false };
    }
    return { ...state, phase: "break", secondsLeft: config.breakMinutes * 60, running: false };
  }
  if (state.phase === "break") {
    return { ...state, phase: "work", round: state.round + 1, secondsLeft: config.workMinutes * 60, running: false };
  }
  // long_break ended → all done
  return { ...state, done: true, running: false, secondsLeft: 0 };
}

export function phaseLabel(phase: Phase): string {
  return phase === "work" ? "Work" : phase === "break" ? "Break" : "Long break";
}

export function phaseMinutes(phase: Phase, config: PomodoroConfig): number {
  return phase === "work" ? config.workMinutes : phase === "break" ? config.breakMinutes : config.longBreakMinutes;
}

/** Format seconds as MM:SS */
export function fmt(s: number): string {
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/** Request notification permission if not already granted. */
export async function requestNotificationPermission(): Promise<boolean> {
  if (typeof Notification === "undefined") return false;
  if (Notification.permission === "granted") return true;
  if (Notification.permission === "denied") return false;
  const result = await Notification.requestPermission();
  return result === "granted";
}

/** Send a browser notification. */
export function notify(title: string, body: string): void {
  if (typeof Notification !== "undefined" && Notification.permission === "granted") {
    new Notification(title, { body, icon: "/icon-192.png", tag: "pomodoro" });
  }
}
