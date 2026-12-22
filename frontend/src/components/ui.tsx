"use client";

import { Loader2 } from "lucide-react";
import Link from "next/link";
import { ApiError, type Level } from "@/lib/api";
import { useDocuments } from "@/lib/useDocuments";

export function errorMessage(e: unknown, fallback = "Something went wrong. Please try again."): string {
  return e instanceof ApiError ? e.message + (e.upgrade ? " Upgrade options are coming soon." : "") : fallback;
}

export function Page({ title, action, children, wide }: { title: string; action?: React.ReactNode; children: React.ReactNode; wide?: boolean }) {
  return (
    <div className="h-full overflow-y-auto">
      <div className={`mx-auto w-full px-4 py-16 ${wide ? "max-w-4xl" : "max-w-3xl"}`}>
        <div className="mb-6 flex items-center justify-between gap-3">
          <h1 className="text-2xl font-medium">{title}</h1>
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

export const btnPrimary =
  "inline-flex items-center justify-center gap-2 rounded-full bg-white px-5 py-2.5 text-sm font-medium text-black transition hover:bg-white/90 disabled:opacity-50";
export const btnGhost =
  "inline-flex items-center justify-center gap-2 rounded-full border border-line px-4 py-2 text-sm transition hover:bg-white/10 disabled:opacity-50";
export const card = "rounded-2xl border border-line bg-surface/40 p-5";
const field = "rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-white/40";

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
    <select value={value} onChange={(e) => onChange(e.target.value as T)} className={`${field} w-full`}>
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
  const { docs, loaded } = useDocuments();
  const ready = docs.filter((d) => d.status === "ready");
  if (!loaded) return <Spinner />;
  if (ready.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-line p-4 text-sm text-muted">
        You need a processed document first. <Link href="/documents" className="text-white underline">Upload one</Link>.
      </p>
    );
  }
  return (
    <fieldset className="space-y-1">
      <legend className="mb-1 text-sm text-muted">Use</legend>
      <label className="flex cursor-pointer items-center gap-2 text-sm">
        <input type="radio" name="docscope" checked={value.length === 0} onChange={() => onChange([])} /> All my documents
      </label>
      {ready.map((d) => (
        <label key={d.id} className="flex cursor-pointer items-center gap-2 text-sm">
          <input type="checkbox" checked={value.includes(d.id)} onChange={(e) => onChange(e.target.checked ? [...value, d.id] : value.filter((x) => x !== d.id))} />
          <span className="truncate">{d.filename}</span>
        </label>
      ))}
    </fieldset>
  );
}

export const when = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
