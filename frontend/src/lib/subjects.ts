import type { Doc } from "./api";

export type Subject = { name: string; ids: string[]; total: number };

/** The student's subjects, A to Z, each with its ready documents (what a picker can use) and its document count. */
export function subjectsOf(docs: Pick<Doc, "id" | "status" | "subject">[]): Subject[] {
  const by = new Map<string, Subject>();
  for (const d of docs) {
    if (!d.subject) continue;
    const s = by.get(d.subject) ?? { name: d.subject, ids: [], total: 0 };
    s.total++;
    if (d.status === "ready") s.ids.push(d.id);
    by.set(d.subject, s);
  }
  return [...by.values()].sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base" }));
}

export const UNSORTED = "\u0000unsorted";

/** Documents under a filter: everything, one subject, or the ones with no subject yet. */
export function filterBySubject<T extends Pick<Doc, "subject">>(docs: T[], filter: string | null): T[] {
  if (filter === null) return docs;
  return docs.filter((d) => (filter === UNSORTED ? !d.subject : d.subject === filter));
}

/** True when the selection is exactly these ids (order does not matter). */
export function sameIds(a: string[], b: string[]): boolean {
  return a.length === b.length && b.every((x) => a.includes(x));
}
