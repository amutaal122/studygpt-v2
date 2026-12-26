"use client";

import { sameIds, subjectsOf } from "@/lib/subjects";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";
import { ApiError, type Level } from "@/lib/api";
import { useDocuments } from "@/lib/useDocuments";

export function errorMessage(e: unknown, fallback = "Something went wrong. Please try again."): string {
  return e instanceof ApiError ? e.message + (e.upgrade ? " Upgrade options are coming soon." : "") : fallback;
}

export function Page({ title, action, children, wide }: { title: string; action?: React.ReactNode; children: React.ReactNode; wide?: boolean }) {
  return (
    <div className="h-full overflow-y-auto">
      <div className={`mx-auto w-full px-4 py-16 ${wide ? "max-w-4xl" : "max-w-3xl"}`}>
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <h1 dir="auto" className="min-w-0 break-words text-2xl font-medium">{title}</h1>
          {action}
        </div>
        {children}
      </div>
    </div>
  );
}

export function ErrorBox({ children }: { children: React.ReactNode }) {
  return <p role="alert" className="mb-4 rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-200">{children}</p>;
}

export function Spinner() {
  return <Loader2 className="mx-auto size-5 animate-spin text-muted" role="status" aria-label="Loading" />;
}

// pointer-coarse: phones and tablets get 44px tap targets; mouse users keep the compact size.
export const btnPrimary =
  "inline-flex items-center justify-center gap-2 rounded-full bg-white px-5 py-2.5 text-sm font-medium text-black transition hover:bg-white/90 disabled:opacity-50 pointer-coarse:min-h-11";
export const btnGhost =
  "inline-flex items-center justify-center gap-2 rounded-full border border-line px-4 py-2 text-sm transition hover:bg-white/10 disabled:opacity-50 pointer-coarse:min-h-11 pointer-coarse:min-w-11";
/** A small icon-only button (copy, listen, delete in a row). */
export const btnIcon =
  "inline-flex items-center justify-center rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-white pointer-coarse:min-h-11 pointer-coarse:min-w-11";

export function BackgroundHint() {
  return <span role="status">Working on it. You can keep studying or open another page: it finishes in the background and shows up at the top.</span>;
}
export const card = "rounded-2xl border border-line bg-surface/40 p-5";
const field = "rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40";
/** A checkbox or radio row: the whole label is the tap target, taller on touch screens. */
export const choice = "flex cursor-pointer items-center gap-2 text-sm pointer-coarse:min-h-11";
export const tick = "shrink-0 pointer-coarse:size-5";

export function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block text-muted">{label}</span>
      {children}
    </label>
  );
}

export function Select<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: { value: T; label: string }[] }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value as T)} className={`${field} w-full pointer-coarse:min-h-11`}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}

export const LEVEL_OPTIONS: { value: Level | ""; label: string }[] = [
  { value: "", label: "My default level" },
  { value: "school", label: "School" },
  { value: "university", label: "University" },
  { value: "competitive", label: "Competitive exam" },
];

/** Choose which documents to use. An empty selection means all processed documents. */
export function DocPicker({ value, onChange }: { value: string[]; onChange: (ids: string[]) => void }) {
  const { docs, loaded, listed } = useDocuments();
  // Drop picks for documents that have since been deleted.
  useEffect(() => {
    if (!listed) return;
    const kept = value.filter((id) => docs.some((d) => d.id === id));
    if (kept.length !== value.length) onChange(kept);
  }, [listed, docs, value, onChange]);
  const ready = docs.filter((d) => d.status === "ready");
  if (!loaded) return <Spinner />;
  if (ready.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-line p-4 text-sm text-muted">
        You need a processed document first. <Link href="/documents" className="text-white underline">Upload one</Link>.
      </p>
    );
  }
  const subjects = subjectsOf(ready);
  return (
    <fieldset className="space-y-1">
      <legend className="mb-1 text-sm text-muted">Use</legend>
      {subjects.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-2" role="group" aria-label="Pick a whole subject">
          {subjects.filter((s) => s.ids.length > 0).map((s) => {
            const on = sameIds(value, s.ids);
            return (
              <button key={s.name} type="button" aria-pressed={on} onClick={() => onChange(on ? [] : s.ids)}
                className={`rounded-full border px-3 py-1 text-xs transition hover:bg-white/10 pointer-coarse:min-h-11 pointer-coarse:px-4 ${on ? "border-white bg-white/10" : "border-line"}`}>
                {s.name} ({s.ids.length})
              </button>
            );
          })}
        </div>
      )}
      <label className={choice}>
        <input type="radio" name="docscope" className={tick} checked={value.length === 0} onChange={() => onChange([])} /> All my documents
      </label>
      {ready.map((d) => (
        <label key={d.id} className={choice}>
          <input type="checkbox" className={tick} checked={value.includes(d.id)} onChange={(e) => onChange(e.target.checked ? [...value, d.id] : value.filter((x) => x !== d.id))} />
          <span className="truncate">{d.filename}</span>
        </label>
      ))}
    </fieldset>
  );
}

export const when = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
