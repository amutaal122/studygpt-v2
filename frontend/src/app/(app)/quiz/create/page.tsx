"use client";

import { Loader2, PenLine, Plus, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { btnGhost, btnPrimary, card, ErrorBox, errorMessage, Field, Page, Select } from "@/components/ui";
import { createCustomQuiz, type CustomQuestionIn } from "@/lib/api";

type QType = "mcq" | "true_false" | "short_answer";
const TYPE_OPTIONS = [
  { value: "mcq" as const, label: "Multiple choice" },
  { value: "true_false" as const, label: "True / False" },
  { value: "short_answer" as const, label: "Short answer" },
];

function emptyQuestion(): CustomQuestionIn {
  return { text: "", type: "mcq", choices: ["", ""], correct_answer: "", topic: null };
}

export default function CreateQuizPage() {
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [questions, setQuestions] = useState<CustomQuestionIn[]>([emptyQuestion()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function updateQ(i: number, patch: Partial<CustomQuestionIn>) {
    setQuestions((qs) => qs.map((q, idx) => (idx === i ? { ...q, ...patch } : q)));
  }

  function removeQ(i: number) {
    setQuestions((qs) => qs.filter((_, idx) => idx !== i));
  }

  function changeType(i: number, type: QType) {
    const q = questions[i];
    if (type === "mcq") {
      updateQ(i, { type, choices: q.choices?.length ? q.choices : ["", ""], correct_answer: "" });
    } else {
      updateQ(i, { type, choices: null, correct_answer: type === "true_false" ? "true" : "" });
    }
  }

  function addChoice(i: number) {
    const q = questions[i];
    if ((q.choices?.length ?? 0) < 6) {
      updateQ(i, { choices: [...(q.choices || []), ""] });
    }
  }

  function removeChoice(qi: number, ci: number) {
    const q = questions[qi];
    const next = (q.choices || []).filter((_, idx) => idx !== ci);
    const patch: Partial<CustomQuestionIn> = { choices: next };
    if (q.correct_answer === q.choices?.[ci]) patch.correct_answer = "";
    updateQ(qi, patch);
  }

  function setChoice(qi: number, ci: number, val: string) {
    const q = questions[qi];
    const next = (q.choices || []).map((c, idx) => (idx === ci ? val : c));
    updateQ(qi, { choices: next });
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const quiz = await createCustomQuiz({ title, questions });
      // This page is kept for the way back, so it must not stay busy or hold the saved quiz.
      setBusy(false);
      setTitle("");
      setQuestions([emptyQuestion()]);
      router.push(`/quiz?id=${quiz.id}`);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  const valid = title.trim() && questions.length > 0 && questions.every((q) => {
    if (!q.text.trim() || !q.correct_answer.trim()) return false;
    if (q.type === "mcq") {
      if (!q.choices || q.choices.length < 2 || q.choices.some((c) => !c.trim())) return false;
      if (!q.choices.includes(q.correct_answer)) return false;
    }
    return true;
  });

  return (
    <Page title="Create Quiz" action={<button onClick={() => router.push("/quiz")} className={btnGhost}>Cancel</button>}>
      {error && <ErrorBox>{error}</ErrorBox>}
      <form onSubmit={save} className="space-y-6">
        <Field label="Quiz title">
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="e.g. Chapter 5 Review"
            className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40" />
        </Field>

        {questions.map((q, i) => (
          <div key={i} className={`${card} space-y-3`}>
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-muted">Question {i + 1}</span>
              {questions.length > 1 && (
                <button type="button" onClick={() => removeQ(i)} className="text-red-400 hover:text-red-300"><Trash2 className="size-4" /></button>
              )}
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Type">
                <Select value={q.type} onChange={(v: string) => changeType(i, v as QType)} options={TYPE_OPTIONS} />
              </Field>
              <Field label="Topic (optional)">
                <input value={q.topic ?? ""} onChange={(e) => updateQ(i, { topic: e.target.value || null })} maxLength={120} placeholder="e.g. Photosynthesis"
                  className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40" />
              </Field>
            </div>

            <Field label="Question text">
              <textarea value={q.text} onChange={(e) => updateQ(i, { text: e.target.value })} rows={2} maxLength={2000} placeholder="Type your question"
                className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40" />
            </Field>

            {q.type === "mcq" && (
              <div className="space-y-2">
                <span className="text-xs text-muted">Choices (click radio to mark correct)</span>
                {q.choices?.map((c, ci) => (
                  <div key={ci} className="flex items-center gap-2">
                    <input type="radio" name={`correct-${i}`} checked={q.correct_answer === c && c !== ""}
                      onChange={() => updateQ(i, { correct_answer: c })} className="accent-white" />
                    <input value={c} onChange={(e) => setChoice(i, ci, e.target.value)} placeholder={`Choice ${ci + 1}`}
                      className="flex-1 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm outline-none focus:border-white/40" />
                    {(q.choices?.length ?? 0) > 2 && (
                      <button type="button" onClick={() => removeChoice(i, ci)} className="text-muted hover:text-red-400"><Trash2 className="size-3.5" /></button>
                    )}
                  </div>
                ))}
                {(q.choices?.length ?? 0) < 6 && (
                  <button type="button" onClick={() => addChoice(i)} className={`${btnGhost} text-xs`}><Plus className="size-3.5" />Add choice</button>
                )}
              </div>
            )}

            {q.type === "true_false" && (
              <Field label="Correct answer">
                <Select value={q.correct_answer} onChange={(v: string) => updateQ(i, { correct_answer: v })}
                  options={[{ value: "true", label: "True" }, { value: "false", label: "False" }]} />
              </Field>
            )}

            {q.type === "short_answer" && (
              <Field label="Correct answer">
                <input value={q.correct_answer} onChange={(e) => updateQ(i, { correct_answer: e.target.value })} maxLength={2000} placeholder="Expected answer"
                  className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40" />
              </Field>
            )}
          </div>
        ))}

        <button type="button" onClick={() => setQuestions((qs) => [...qs, emptyQuestion()])} className={`${btnGhost} w-full justify-center`}>
          <Plus className="size-4" />Add question
        </button>

        <button type="submit" disabled={busy || !valid} className={`${btnPrimary} w-full justify-center`}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : <PenLine className="size-4" />}
          {busy ? "Saving…" : "Save quiz"}
        </button>
      </form>
    </Page>
  );
}
