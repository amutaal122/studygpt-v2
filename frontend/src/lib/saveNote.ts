import type { Source } from "./api";

/** A note made from a chat answer: the question as the title, the answer as written (citations kept), then its sources. */
export function noteFromAnswer(question: string | undefined, answer: string, sources: Pick<Source, "n" | "filename" | "page">[]): { title: string; content: string } {
  const firstLine = answer.split("\n").map((l) => l.replace(/^[#>*\-\s]+/, "").trim()).find(Boolean) ?? "";
  const clean = (s: string) => s.replace(/\s+/g, " ").trim();
  const title = clean(question || firstLine || "Chat answer").slice(0, 120);
  // Only the sources the answer actually cites, so the list matches the [n] markers in the text.
  const cited = sources.filter((s) => new RegExp(`\\[${s.n}\\]`).test(answer));
  const list = cited.map((s) => `- [${s.n}] ${s.filename}${s.page ? `, p. ${s.page}` : ""}`).join("\n");
  const body = question ? `**Question:** ${clean(question)}\n\n${answer.trim()}` : answer.trim();
  return { title, content: list ? `${body}\n\n---\n**Sources**\n${list}\n` : `${body}\n` };
}
