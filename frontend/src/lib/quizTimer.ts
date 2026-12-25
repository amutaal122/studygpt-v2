// Timed quizzes: the student picks seconds per question; the whole quiz gets that many seconds per question.

export const PACE_OPTIONS = [
  { value: "0", label: "No timer" },
  { value: "30", label: "30 seconds per question (fast)" },
  { value: "60", label: "1 minute per question" },
  { value: "120", label: "2 minutes per question (exam pace)" },
] as const;

/** Total seconds for a quiz, or null when untimed. */
export function totalSeconds(secondsPerQuestion: number, questions: number): number | null {
  return secondsPerQuestion > 0 && questions > 0 ? secondsPerQuestion * questions : null;
}

/** Whole seconds left until `deadline` (ms since epoch), never below 0. Uses the clock, not a counter, so a
 *  throttled background tab cannot make the quiz run longer than it should. */
export function secondsLeft(deadline: number, now: number): number {
  return Math.max(0, Math.ceil((deadline - now) / 1000));
}

/** 75 -> "1:15", 3725 -> "1:02:05". */
export function formatClock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const two = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${two(m)}:${two(r)}` : `${m}:${two(r)}`;
}

/** "about 10 minutes" for the setup screen. */
export function describeTotal(seconds: number): string {
  const m = Math.round(seconds / 60);
  if (seconds < 90) return `${seconds} seconds`;
  return `about ${m} minute${m === 1 ? "" : "s"}`;
}

export type Urgency = "calm" | "low" | "critical";
/** How worried the clock should look: under a minute (or a fifth of a short quiz) is low, under 15 seconds critical. */
export function urgency(left: number, total: number): Urgency {
  if (left <= 15) return "critical";
  return left <= Math.min(60, total / 5) ? "low" : "calm";
}
