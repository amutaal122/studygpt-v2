"use client";

import { BarChart3, Bookmark, CheckCircle2, ChevronDown, ChevronUp, ClipboardCheck, Clock, Layers, Loader2, Minus, PenLine, Timer, TrendingDown, TrendingUp, XCircle, Zap } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApp, useBackgroundJob } from "@/components/AppContext";
import { BackgroundHint, btnGhost, btnIcon, btnPrimary, card, choice, tick, DocPicker, ErrorBox, errorMessage, Field, LEVEL_OPTIONS, Page, Select, Spinner, when } from "@/components/ui";
import { describeTotal, formatClock, PACE_OPTIONS, secondsLeft, totalSeconds, urgency } from "@/lib/quizTimer";
import { api, bookmarkQuestion, listBookmarks, logStudySession, unbookmarkQuestion, type DifficultyRecommendation, type Level, type Quiz, type QuizListItem, type QuizResultItem, type QuizSubmitResult, type WeakTopic } from "@/lib/api";

// `quiz` is what is being taken or shown; `full` is the whole quiz, which differs when retaking only missed questions.
type Phase =
  | { kind: "setup" }
  | { kind: "taking"; quiz: Quiz; full: Quiz; subset: boolean; pace: number }
  | { kind: "results"; quiz: Quiz; full: Quiz; subset: boolean; pace: number; res: QuizSubmitResult };

const TYPES = [
  { value: "mcq", label: "Multiple choice" },
  { value: "tf", label: "True / false" },
  { value: "short", label: "Short answer" },
] as const;
type QType = (typeof TYPES)[number]["value"];

export default function QuizPage() {
  const [phase, setPhase] = useState<Phase>({ kind: "setup" });
  const [notice, setNotice] = useState<string | null>(null);
  const start = useCallback((quiz: Quiz, pace = 0) => { setNotice(null); setPhase({ kind: "taking", quiz, full: quiz, subset: false, pace }); }, []);
  const params = useSearchParams();
  const openId = params.get("id");
  const openPace = Math.max(0, Math.min(600, Number(params.get("pace")) || 0));

  // /quiz?id=… opens a saved quiz straight away (the background-task tray links here).
  useEffect(() => {
    if (!openId) return;
    let alive = true;
    api<Quiz>(`/quizzes/${encodeURIComponent(openId)}`)
      .then((q) => { if (alive) { setNotice(null); start(q, openPace); } })
      .catch((e) => { if (alive) { setNotice(errorMessage(e)); setPhase({ kind: "setup" }); } })
      .finally(() => { if (alive) window.history.replaceState(null, "", "/quiz"); });
    return () => { alive = false; };
  }, [openId, openPace, start]);

  // key: opening another quiz from the tray while taking one starts it fresh, not at the old question.
  if (phase.kind === "taking") return <Taking key={`${phase.quiz.id}:${phase.subset}`} quiz={phase.quiz} subset={phase.subset} pace={phase.pace} onDone={(res) => setPhase({ ...phase, kind: "results", res })} onExit={() => setPhase({ kind: "setup" })} />;
  if (phase.kind === "results") {
    const { quiz, full, subset, pace, res } = phase;
    const missed = res.results.filter((r) => r.correct !== true).map((r) => r.question_id);
    return (
      <Results quiz={quiz} res={res}
        onRegraded={(r) => setPhase({ ...phase, res: r })}
        onRetake={() => setPhase({ kind: "taking", quiz, full, subset, pace })}
        onRetakeMissed={missed.length === 0 ? undefined : () =>
          setPhase({ kind: "taking", quiz: { ...full, questions: full.questions.filter((q) => missed.includes(q.id)) }, full, subset: true, pace })}
        onNew={() => setPhase({ kind: "setup" })} />
    );
  }
  return <Setup onStart={start} notice={notice} clearNotice={() => setNotice(null)} />;
}

function Setup({ onStart, notice, clearNotice }: { onStart: (q: Quiz, pace: number) => void; notice: string | null; clearNotice: () => void }) {
  const { busy, run } = useBackgroundJob();
  const [docs, setDocs] = useState<string[]>([]);
  const [n, setN] = useState(5);
  const [types, setTypes] = useState<QType[]>(["mcq", "tf"]);
  const [difficulty, setDifficulty] = useState<"easy" | "medium" | "hard">("medium");
  const [level, setLevel] = useState<Level | "">("");
  const [pace, setPace] = useState("0");
  const [error, setError] = useState<string | null>(null);
  const [past, setPast] = useState<QuizListItem[] | null>(null);
  const [weak, setWeak] = useState<WeakTopic[]>([]);
  const [rec, setRec] = useState<DifficultyRecommendation | null>(null);
  const [recOpen, setRecOpen] = useState(true);

  useEffect(() => {
    let alive = true;
    api<QuizListItem[]>("/quizzes").then((r) => alive && setPast(r)).catch(() => alive && setPast([]));
    api<WeakTopic[]>("/quizzes/weak-topics").then((r) => alive && setWeak(r.filter((t) => t.weak))).catch(() => {});
    api<DifficultyRecommendation>("/quizzes/difficulty-recommendation").then((r) => {
      if (alive && Object.values(r.by_difficulty).some((d) => d.attempts > 0)) setRec(r);
    }).catch(() => {});
    return () => { alive = false; };
  }, []);

  function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    clearNotice();
    run({
      label: `Quiz: ${n} question${n === 1 ? "" : "s"}`,
      work: () => api<Quiz>("/quizzes", {
        method: "POST",
        body: JSON.stringify({ n_questions: n, types, difficulty, document_ids: docs.length ? docs : null, level: level || null }),
      }),
      href: (q) => `/quiz?id=${q.id}${pace !== "0" ? `&pace=${pace}` : ""}`,
      onDone: (q) => onStart(q, Number(pace)),
      onError: setError,
    });
  }

  async function open(id: string) {
    setError(null);
    try {
      onStart(await api<Quiz>(`/quizzes/${id}`), Number(pace));
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <Page title="Quizzes" action={<div className="flex gap-2">{[
      { href: "/quiz/create", icon: PenLine, label: "Create" },
      { href: "/quiz/bookmarks", icon: Bookmark, label: "Bookmarks" },
      { href: "/quiz/analytics", icon: BarChart3, label: "Analytics" },
    ].map(({ href, icon: Icon, label }) => (
      <Link key={href} href={href} className="pointer-coarse:min-h-11 inline-flex items-center gap-2 rounded-full border border-line px-4 py-2 text-sm transition hover:bg-white/10"><Icon className="size-4" /> {label}</Link>
    ))}</div>}>
      {(error ?? notice) && <ErrorBox>{error ?? notice}</ErrorBox>}

      {rec && (
        <section className={`${card} mb-6`}>
          <button type="button" onClick={() => setRecOpen(!recOpen)} className="flex w-full items-center justify-between text-left">
            <span className="flex items-center gap-2 text-sm font-medium">
              <Zap className="size-4 text-amber-300" />
              Recommended: <span className="capitalize text-white">{rec.recommended}</span>
            </span>
            {recOpen ? <ChevronUp className="size-4 text-muted" /> : <ChevronDown className="size-4 text-muted" />}
          </button>
          {recOpen && (
            <div className="mt-3 space-y-3">
              <p className="text-sm text-muted">{rec.reason}</p>
              <div className="space-y-2">
                {(["easy", "medium", "hard"] as const).map((d) => {
                  const s = rec.by_difficulty[d];
                  if (!s || s.attempts === 0) return null;
                  return (
                    <div key={d} className="text-sm">
                      <div className="mb-1 flex items-center justify-between">
                        <span className="flex items-center gap-1.5 capitalize">
                          {d}
                          {s.trend === "up" && <TrendingUp className="size-3.5 text-emerald-400" />}
                          {s.trend === "down" && <TrendingDown className="size-3.5 text-red-400" />}
                          {s.trend === "stable" && <Minus className="size-3.5 text-muted" />}
                        </span>
                        <span className="text-muted">{s.avg_score}% avg · {s.attempts} attempt{s.attempts !== 1 ? "s" : ""}</span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                        <div className={`h-full rounded-full ${s.avg_score >= 85 ? "bg-emerald-400" : s.avg_score >= 50 ? "bg-amber-400" : "bg-red-400"}`} style={{ width: `${Math.min(100, s.avg_score)}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
              <button type="button" onClick={() => setDifficulty(rec.recommended)} className={btnPrimary + " text-sm"}>
                <ClipboardCheck className="size-4" /> Start {rec.recommended} quiz
              </button>
            </div>
          )}
        </section>
      )}

      <form onSubmit={create} className={`${card} mb-8 space-y-4`}>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Questions">
            <input type="number" min={1} max={20} value={n} onChange={(e) => setN(Math.max(1, Math.min(20, Number(e.target.value) || 1)))}
              className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40" />
          </Field>
          <Field label="Difficulty">
            <Select value={difficulty} onChange={setDifficulty} options={[{ value: "easy", label: "Easy" }, { value: "medium", label: "Medium" }, { value: "hard", label: "Hard" }]} />
          </Field>
          <Field label="Level"><Select value={level} onChange={setLevel} options={LEVEL_OPTIONS} /></Field>
        </div>
        <Field label="Timer">
          <Select value={pace} onChange={setPace} options={[...PACE_OPTIONS]} />
          {pace !== "0" && (
            <span className="mt-1 block text-xs text-muted">
              <Timer className="mr-1 inline size-3.5 align-text-bottom" />
              {describeTotal(Number(pace) * n)} in total. When time runs out, your answers are submitted for you. Also used when you open a past quiz below.
            </span>
          )}
        </Field>
        <fieldset className="flex flex-wrap gap-x-5 gap-y-1">
          <legend className="mb-1 text-sm text-muted">Question types</legend>
          {TYPES.map((t) => (
            <label key={t.value} className={choice}>
              <input type="checkbox" className={tick} checked={types.includes(t.value)}
                onChange={(e) => setTypes((cur) => (e.target.checked ? [...cur, t.value] : cur.filter((x) => x !== t.value)))} />
              {t.label}
            </label>
          ))}
        </fieldset>
        <DocPicker value={docs} onChange={setDocs} />
        <button disabled={busy || types.length === 0} className={btnPrimary}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : <ClipboardCheck className="size-4" />}
          {busy ? "Writing your quiz…" : "Start quiz"}
        </button>
        {types.length === 0 && <p className="text-xs text-amber-300">Choose at least one question type.</p>}
        {busy && <p className="text-xs text-muted"><BackgroundHint /></p>}
      </form>

      {weak.length > 0 && (
        <section className="mb-8">
          <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Topics to revise</h2>
          <ul className="space-y-2">
            {weak.slice(0, 5).map((t) => (
              <li key={t.topic} className="flex items-center justify-between rounded-xl border border-line px-4 py-2 text-sm">
                <span>{t.topic}</span>
                <span className="text-red-300">{Math.round(t.accuracy * 100)}% ({t.correct}/{t.total})</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Past quizzes</h2>
      {past === null ? <Spinner /> : past.length === 0 ? <p className="text-sm text-muted">No quizzes yet.</p> : (
        <ul className="divide-y divide-line rounded-2xl border border-line">
          {past.map((q) => (
            <li key={q.id}>
              <button onClick={() => open(q.id)} className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-white/5">
                <span className="truncate">{q.title}</span>
                <span className="shrink-0 text-xs text-muted">{q.difficulty} · {when(q.created_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}

function Taking({ quiz, subset, pace, onDone, onExit }: { quiz: Quiz; subset: boolean; pace: number; onDone: (r: QuizSubmitResult) => void; onExit: () => void }) {
  const { refreshUsage } = useApp();
  const [i, setI] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const total = totalSeconds(pace, quiz.questions.length);
  // The deadline is fixed when the quiz opens; the clock is read from it, so it cannot drift or be paused.
  const [deadline] = useState(() => (total ? Date.now() + total * 1000 : null));
  const [left, setLeft] = useState<number | null>(total);
  const timeUp = left === 0;
  const [openedAt] = useState(() => Date.now());
  const autoSubmitted = useRef(false);
  const q = quiz.questions[i];
  const last = i === quiz.questions.length - 1;
  const answered = quiz.questions.filter((x) => (answers[x.id] ?? "").trim() !== "").length;
  const set = (v: string) => setAnswers((a) => ({ ...a, [q.id]: v }));

  const submit = useCallback(async (auto = false) => {
    const unanswered = quiz.questions.length - answered;
    if (!auto && unanswered > 0 && !window.confirm(`${unanswered} question${unanswered > 1 ? "s are" : " is"} unanswered and will be marked wrong. Submit anyway?`)) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api<QuizSubmitResult>(`/quizzes/${quiz.id}/submit`, {
        method: "POST",
        body: JSON.stringify({
          answers: quiz.questions.map((x) => ({ question_id: x.id, response: answers[x.id] ?? "" })),
          ...(subset ? { only: quiz.questions.map((x) => x.id) } : {}),
        }),
      });
      logStudySession("quiz", (Date.now() - openedAt) / 1000, { quiz_id: quiz.id });
      refreshUsage();
      onDone(res);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }, [quiz, subset, answers, answered, onDone, openedAt, refreshUsage]);

  useEffect(() => {
    if (deadline === null) return;
    const tick = () => setLeft(secondsLeft(deadline, Date.now()));
    tick();
    const t = setInterval(tick, 500);
    return () => clearInterval(t);
  }, [deadline]);

  // Time is up: submit what is there, once. If that fails the student sees the error and can press Submit.
  useEffect(() => {
    if (!timeUp || autoSubmitted.current) return;
    autoSubmitted.current = true;
    void submit(true);
  }, [timeUp, submit]);

  const exit = () => { if (answered === 0 || window.confirm("Leave this quiz? Your answers will be lost.")) onExit(); };

  if (!q) return <Page title={quiz.title}><p className="text-muted">This quiz has no questions.</p><button onClick={onExit} className={`${btnGhost} mt-4`}>Back</button></Page>;

  const optionBtn = (selected: boolean) =>
    `w-full rounded-xl border px-4 py-3 text-left transition ${selected ? "border-white bg-white/10" : "border-line hover:bg-white/5"}`;

  return (
    <Page title={quiz.title} action={<button onClick={exit} className={btnGhost}>Exit</button>}>
      {total !== null && left !== null && (() => {
        const u = urgency(left, total);
        const tone = u === "critical" ? "border-red-500/60 bg-red-500/10 text-red-200" : u === "low" ? "border-amber-500/50 bg-amber-500/10 text-amber-200" : "border-line text-muted";
        return (
          <div className="sticky top-0 z-10 -mx-1 mb-4">
            <p role="timer" aria-label="Time left" className={`flex items-center justify-between rounded-xl border bg-black/90 px-4 py-2 text-sm backdrop-blur ${tone}`}>
              <span className="flex items-center gap-2"><Timer className="size-4" /> Time left</span>
              <span className="font-mono text-base tabular-nums">{formatClock(left)}</span>
            </p>
            <p role="status" className="sr-only">{timeUp ? "Time is up. Submitting your answers." : u === "low" ? "Less than a minute left." : ""}</p>
          </div>
        );
      })()}
      {timeUp && (
        <p role="alert" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
          <span>{busy ? "Time is up. Your answers are being submitted." : "Time is up. Your answers have not been submitted yet."}</span>
          {!busy && <button onClick={() => submit(true)} className={btnGhost}>Submit now</button>}
        </p>
      )}
      <div className="mb-2 flex justify-between text-sm text-muted">
        <span>Question {i + 1} of {quiz.questions.length}</span><span>{answered} answered</span>
      </div>
      <div className="mb-6 h-1.5 overflow-hidden rounded-full bg-white/10" role="progressbar" aria-valuemin={0} aria-valuemax={quiz.questions.length} aria-valuenow={i + 1}>
        <div className="h-full rounded-full bg-white/70" style={{ width: `${((i + 1) / quiz.questions.length) * 100}%` }} />
      </div>
      {error && <ErrorBox>{error}</ErrorBox>}
      <p dir="auto" className="mb-1 text-xs uppercase tracking-wide text-muted">{q.topic}</p>
      <h2 dir="auto" className="mb-5 text-lg">{q.question}</h2>

      <div className="space-y-2" role={q.type === "short" ? undefined : "radiogroup"} aria-label="Answer">
        {q.type === "mcq" && q.options?.map((o, idx) => (
          <button key={idx} role="radio" aria-checked={answers[q.id] === String(idx)} onClick={() => set(String(idx))} className={optionBtn(answers[q.id] === String(idx))} dir="auto">
            <span className="mr-3 text-muted">{String.fromCharCode(65 + idx)}</span>{o}
          </button>
        ))}
        {q.type === "tf" && (["true", "false"] as const).map((v) => (
          <button key={v} role="radio" aria-checked={answers[q.id] === v} onClick={() => set(v)} className={optionBtn(answers[q.id] === v)}>
            {v === "true" ? "True" : "False"}
          </button>
        ))}
        {q.type === "short" && (
          <textarea dir="auto" rows={4} maxLength={2000} value={answers[q.id] ?? ""} onChange={(e) => set(e.target.value)} placeholder="Type your answer"
            aria-label="Your answer" className="w-full rounded-xl border border-line bg-surface px-4 py-3 outline-none focus:border-white/40" />
        )}
      </div>

      <div className="mt-8 flex justify-between">
        <button onClick={() => setI(i - 1)} disabled={i === 0 || busy} className={btnGhost}>Previous</button>
        {last ? (
          <button onClick={() => submit()} disabled={busy} className={btnPrimary}>{busy && <Loader2 className="size-4 animate-spin" />}{busy ? "Grading…" : "Submit"}</button>
        ) : (
          <button onClick={() => setI(i + 1)} className={btnPrimary}>Next</button>
        )}
      </div>
    </Page>
  );
}

function shown(r: QuizResultItem, v: string): string {
  if (!v.trim()) return "No answer";
  if (r.type === "mcq") return r.options?.[Number(v)] ?? v;
  if (r.type === "tf") return v === "true" ? "True" : v === "false" ? "False" : v;
  return v;
}

function Results({ quiz, res, onRetake, onRetakeMissed, onRegraded, onNew }: {
  quiz: Quiz; res: QuizSubmitResult; onRetake: () => void; onRetakeMissed?: () => void; onRegraded: (r: QuizSubmitResult) => void; onNew: () => void;
}) {
  const { refreshUsage } = useApp();
  const [grading, setGrading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deck, setDeck] = useState<{ state: "idle" | "saving" | "done"; id?: string; added?: number; already?: number }>({ state: "idle" });
  const missedCount = res.results.filter((r) => r.correct !== true).length;
  const [marked, setMarked] = useState<Set<string> | null>(null); // null until the list arrives

  useEffect(() => {
    let alive = true;
    listBookmarks(100) // the most the server returns, newest first
      .then((rows) => alive && setMarked(new Set(rows.map((b) => b.question.id))))
      .catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, []);

  async function toggleBookmark(id: string) {
    const on = marked?.has(id) ?? false;
    setError(null);
    try {
      await (on ? unbookmarkQuestion(id) : bookmarkQuestion(id));
      setMarked((prev) => {
        const next = new Set(prev);
        if (on) next.delete(id); else next.add(id);
        return next;
      });
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function toFlashcards() {
    setDeck({ state: "saving" });
    setError(null);
    try {
      const r = await api<{ deck_id: string; added: number; already_there: number }>(`/quizzes/${quiz.id}/attempts/${res.attempt_id}/flashcards`, { method: "POST" });
      setDeck({ state: "done", id: r.deck_id, added: r.added, already: r.already_there });
    } catch (e) {
      setError(errorMessage(e));
      setDeck({ state: "idle" });
    }
  }

  async function regrade() {
    setGrading(true);
    setError(null);
    try {
      const r = await api<QuizSubmitResult>(`/quizzes/${quiz.id}/attempts/${res.attempt_id}/regrade`, { method: "POST" });
      refreshUsage();
      onRegraded(r);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setGrading(false);
    }
  }

  return (
    <Page title="Results" wide>
      <div className={`${card} mb-6 text-center`}>
        <p className="text-5xl font-semibold">{res.score}<span className="text-2xl text-muted"> / {res.graded}</span></p>
        {res.percentage !== null && <p className="mt-1 text-muted">{res.percentage}% correct · {quiz.title}</p>}
        {res.pending > 0 && <p className="mt-2 text-sm text-amber-300">{res.pending} short answer{res.pending > 1 ? "s were" : " was"} not graded because the grader was busy. They are not counted in your score.</p>}
        {error && <ErrorBox>{error}</ErrorBox>}
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {res.pending > 0 && (
            <button onClick={regrade} disabled={grading} className={btnGhost}>
              {grading && <Loader2 className="size-4 animate-spin" />}{grading ? "Grading…" : "Grade pending answers"}
            </button>
          )}
          {onRetakeMissed && <button onClick={onRetakeMissed} className={btnGhost}>Retake missed questions</button>}
          {missedCount > 0 && deck.state !== "done" && (
            <button onClick={toFlashcards} disabled={deck.state === "saving"} className={btnGhost}>
              {deck.state === "saving" ? <Loader2 className="size-4 animate-spin" /> : <Layers className="size-4" />} Make flashcards from missed
            </button>
          )}
          <button onClick={onRetake} className={btnGhost}>Retake</button>
          <button onClick={onNew} className={btnPrimary}>New quiz</button>
        </div>
        {deck.state === "done" && (
          <p role="status" className="mt-3 text-sm text-emerald-300">
            {deck.added ? `Added ${deck.added} card${deck.added === 1 ? "" : "s"}` : "Those cards were already in your deck"}
            {deck.added && deck.already ? ` (${deck.already} already there)` : ""}.{" "}
            <Link href={`/flashcards/${deck.id}`} className="underline hover:text-white pointer-coarse:inline-flex pointer-coarse:min-h-11 pointer-coarse:items-center">Open the deck</Link>
          </p>
        )}
      </div>

      {res.by_topic.length > 0 && (
        <section className="mb-6">
          <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">By topic</h2>
          <ul className="space-y-2">
            {res.by_topic.map((t) => (
              <li key={t.topic} className="text-sm">
                <div className="mb-1 flex justify-between"><span>{t.topic}</span><span className={res.weak_topics.includes(t.topic) ? "text-red-300" : "text-muted"}>{t.correct}/{t.total}</span></div>
                <div className="h-1.5 overflow-hidden rounded-full bg-white/10"><div className={`h-full rounded-full ${res.weak_topics.includes(t.topic) ? "bg-red-400" : "bg-emerald-400"}`} style={{ width: `${t.accuracy * 100}%` }} /></div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-muted">Review</h2>
      <ol className="space-y-4">
        {res.results.map((r) => (
          <li key={r.question_id} className={card}>
            <div className="mb-2 flex items-start gap-2">
              {r.correct === true ? <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-emerald-400" aria-label="Correct" />
                : r.correct === false ? <XCircle className="mt-0.5 size-5 shrink-0 text-red-400" aria-label="Incorrect" />
                : <Clock className="mt-0.5 size-5 shrink-0 text-amber-300" aria-label="Not graded" />}
              <p dir="auto" className="min-w-0 flex-1 font-medium">{r.question}</p>
              {marked && (
                <button onClick={() => toggleBookmark(r.question_id)} aria-pressed={marked.has(r.question_id)}
                  aria-label={marked.has(r.question_id) ? "Remove bookmark" : "Bookmark question"}
                  title={marked.has(r.question_id) ? "Remove bookmark" : "Bookmark question"} className={btnIcon}>
                  <Bookmark className={`size-4 ${marked.has(r.question_id) ? "fill-current text-white" : ""}`} />
                </button>
              )}
            </div>
            <p dir="auto" className="text-sm"><span className="text-muted">Your answer: </span>{shown(r, r.your_response)}</p>
            {r.correct !== true && <p dir="auto" className="text-sm"><span className="text-muted">Correct answer: </span>{r.type === "tf" ? (r.correct_answer === "true" ? "True" : "False") : r.correct_answer}</p>}
            {r.feedback && <p dir="auto" className="mt-1 text-sm text-muted">{r.feedback}</p>}
            {r.explanation && <p dir="auto" className="mt-2 text-sm">{r.explanation}</p>}
            {r.source?.quote && (
              <details className="mt-2 text-xs text-muted">
                <summary className="cursor-pointer">From {r.source.filename}{r.source.page ? `, page ${r.source.page}` : ""}</summary>
                <p dir="auto" className="mt-1 border-l-2 border-line pl-3">{r.source.quote}</p>
              </details>
            )}
          </li>
        ))}
      </ol>
    </Page>
  );
}
