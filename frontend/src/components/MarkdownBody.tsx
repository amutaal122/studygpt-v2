"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Source } from "@/lib/api";
import { plainMath } from "@/lib/plainMath";

// Turn valid [n] markers into #cite-n links, but never inside code (where [1] is usually an array index).
// Some models cite as 【1†L1-L3】 or with full-width brackets; treat those like [1].
const MARK = /[[【〔［]\s*(\d{1,2})(?:†[^\]】〕］\n]*)?\s*[\]】〕］]/g;

/** Tidies the prose of an answer: plain maths, and citation links. Code blocks and inline code stay as written. */
export function linkCitations(text: string, max: number): string {
  return text
    .split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/g)
    .map((part, i) => {
      if (i % 2 === 1) return part;
      const prose = plainMath(part);
      if (max === 0) return prose;
      return prose.replace(MARK, (m, n) => (Number(n) >= 1 && Number(n) <= max ? `[${n}](#cite-${n})` : m));
    })
    .join("");
}

export default function MarkdownBody({ text, sources }: { text: string; sources: Source[] }) {
  const byN = new Map(sources.map((s) => [s.n, s]));
  return (
    <div className="md" dir="auto">
      {/* No raw HTML: react-markdown ignores it by default, so model or document text cannot inject markup. */}
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a({ href, children }) {
            const m = href?.match(/^#cite-(\d+)$/);
            if (m) {
              const s = byN.get(Number(m[1]));
              return (
                <sup>
                  <span
                    title={s ? `${s.filename}${s.page ? ` · page ${s.page}` : ""}` : "Source"}
                    className="mx-0.5 inline-flex min-w-5 cursor-help items-center justify-center rounded-md bg-white/15 px-1 text-[11px] font-medium text-white no-underline"
                  >
                    {m[1]}
                  </span>
                </sup>
              );
            }
            return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
          },
        }}
      >
        {linkCitations(text, sources.length ? Math.max(...sources.map((s) => s.n)) : 0)}
      </ReactMarkdown>
    </div>
  );
}
