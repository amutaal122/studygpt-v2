import { card } from "@/components/ui";

const STEPS = ["bg-white/5", "bg-violet-900", "bg-violet-700", "bg-violet-500", "bg-violet-300"]; // one hue: more is brighter
const LABELS = ["None", "Under 15 min", "15 to 29 min", "30 to 59 min", "1 hour or more"];

export const step = (minutes: number) => (minutes <= 0 ? 0 : minutes < 15 ? 1 : minutes < 30 ? 2 : minutes < 60 ? 3 : 4);
const say = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });

/** Twelve weeks of study time: one column per week, Monday at the top. */
export function Heatmap({ days }: { days: { date: string; minutes: number }[] }) {
  if (!days.length) return null;
  const lead = (new Date(`${days[0].date}T00:00:00Z`).getUTCDay() + 6) % 7; // blanks, so the first column starts on a Monday
  const studied = days.filter((d) => d.minutes > 0);
  return (
    <section className={`${card} mt-6`}>
      <h2 className="mb-4 text-sm font-medium uppercase tracking-wide text-muted">Last 12 weeks</h2>
      <div className="overflow-x-auto pb-1">
        <div role="img" aria-label={`You studied on ${studied.length} of the last ${days.length} days`}
          className="grid w-max grid-flow-col grid-rows-7 gap-1">
          {Array.from({ length: lead }, (_, i) => <span key={`b${i}`} />)}
          {days.map((d) => <span key={d.date} title={`${say(d.date)}: ${d.minutes} min`} className={`size-4 rounded-[4px] sm:size-5 ${STEPS[step(d.minutes)]}`} />)}
        </div>
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {LABELS.map((l, i) => <li key={l} className="flex items-center gap-1.5"><span className={`size-3 rounded-[3px] ${STEPS[i]}`} /> {l}</li>)}
      </ul>
      {studied.length > 0 && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-muted hover:text-white">Show as a list</summary>
          <ul className="mt-2 max-h-60 overflow-y-auto">
            {[...studied].reverse().map((d) => <li key={d.date} className="flex justify-between py-1"><span>{say(d.date)}</span><span className="text-muted">{d.minutes} min</span></li>)}
          </ul>
        </details>
      )}
    </section>
  );
}
