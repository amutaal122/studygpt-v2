"use client";

import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { rateAnswer, type Rating } from "@/lib/api";
import { btnIcon } from "./ui";
const PROBLEMS: [Rating, string][] = [["wrong", "Wrong"], ["unclear", "Hard to follow"], ["off_source", "Not from my notes"], ["other", "Something else"]];

export function AnswerRating({ serverId, feedback }: { serverId: string; feedback?: Rating | null }) {
  const [rating, setRating] = useState<Rating | null>(feedback ?? null);
  const [asking, setAsking] = useState(false);
  const [failed, setFailed] = useState(false);
  async function rate(next: Rating | null) {
    const before = rating;
    setRating(next);
    setFailed(false);
    try {
      await rateAnswer(serverId, next);
    } catch {
      setRating(before);
      setFailed(true);
    }
  }
  const down = rating !== null && rating !== "up";
  return (
    <>
      <button onClick={() => { setAsking(false); void rate(rating === "up" ? null : "up"); }} aria-pressed={rating === "up"} aria-label="Good answer" title="Good answer" className={btnIcon}>
        <ThumbsUp className={`size-4 ${rating === "up" ? "fill-current text-white" : ""}`} />
      </button>
      <button onClick={() => { setAsking(!down); void rate(down ? null : "other"); }} aria-pressed={down} aria-label="Bad answer" title="Bad answer" className={btnIcon}>
        <ThumbsDown className={`size-4 ${down ? "fill-current text-white" : ""}`} />
      </button>
      {asking && PROBLEMS.map(([value, label]) => (
        <button key={value} onClick={() => { setAsking(false); void rate(value); }} className="rounded-full border border-line px-3 py-1 text-xs text-muted hover:text-white pointer-coarse:min-h-11">{label}</button>
      ))}
      {failed && <span role="alert" className="px-1 text-xs text-red-300">Could not send. Try again.</span>}
    </>
  );
}
