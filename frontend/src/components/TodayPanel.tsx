"use client";

import { CalendarCheck, Layers, Timer } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type Today } from "@/lib/api";

/** What to do today, on the home screen. Shows nothing until there is something to do. */
export function TodayPanel() {
  const [t, setT] = useState<Today | null>(null);

  useEffect(() => {
    let alive = true;
    api<Today>("/today").then((r) => alive && setT(r)).catch(() => {}); // a nice-to-have: never blocks the chat
    return () => { alive = false; };
  }, []);

  if (!t) return null;
  const open = t.tasks.filter((x) => !x.done);
  if (!t.cards_due && !t.tasks.length) return null;

  const chip = "inline-flex items-center gap-2 rounded-full border border-line px-4 py-2 text-sm hover:bg-white/10 pointer-coarse:min-h-11";
  return (
    <section aria-label="Today" className="mx-auto mt-6 flex w-full max-w-3xl flex-wrap justify-center gap-2 px-4">
      {t.cards_due > 0 && (
        <Link href="/flashcards" className={chip}><Layers className="size-4" /> {t.cards_due} flashcard{t.cards_due === 1 ? "" : "s"} due</Link>
      )}
      {open.slice(0, 2).map((x) => (
        <Link key={`${x.plan_id}-${x.task_id}`} href={`/plans/${x.plan_id}`} className={chip} title={`${x.plan_title}: ${x.days_left} day${x.days_left === 1 ? "" : "s"} to the exam`}>
          <CalendarCheck className="size-4" /> <span dir="auto" className="max-w-56 truncate">{x.text}</span>
        </Link>
      ))}
      {t.tasks.length > 0 && open.length === 0 && <span className={chip}><CalendarCheck className="size-4" /> Today&apos;s plan is done</span>}
      {(open.length > 0 || t.cards_due > 0) && (
        <Link href="/focus" className={chip}><Timer className="size-4" /> {t.focus_minutes ? `${t.focus_minutes} min focused today` : "Start a focus session"}</Link>
      )}
    </section>
  );
}
