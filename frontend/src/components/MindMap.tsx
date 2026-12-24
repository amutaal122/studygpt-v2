"use client";

import { ChevronRight } from "lucide-react";
import { useState } from "react";
import type { Source } from "@/lib/api";
import type { MapNode } from "@/lib/mindmap";

function Badges({ cites, byN }: { cites: number[]; byN: Map<number, Source> }) {
  return (
    <>
      {cites.map((n) => {
        const s = byN.get(n);
        return (
          <sup key={n} title={s ? `${s.filename}${s.page ? ` · page ${s.page}` : ""}` : "Source"}
            className="ml-1 inline-flex min-w-4 cursor-help items-center justify-center rounded bg-white/15 px-1 text-[10px] font-medium">{n}</sup>
        );
      })}
    </>
  );
}

function Branch({ node, depth, byN }: { node: MapNode; depth: number; byN: Map<number, Source> }) {
  const [open, setOpen] = useState(depth < 2); // the first levels start open, the detail starts folded
  const has = node.children.length > 0;
  const tone = depth === 0 ? "border-white bg-white text-black font-medium" : depth === 1 ? "border-white/50 bg-white/10" : "border-line";
  return (
    <li className="relative flex items-center gap-4">
      <div className="flex shrink-0 items-center gap-1">
        <span dir="auto" className={`max-w-64 rounded-xl border px-3 py-1.5 text-sm ${tone}`}>
          {node.label}<Badges cites={node.cites} byN={byN} />
        </span>
        {has && (
          <button onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={`${open ? "Fold" : "Unfold"} ${node.label}`}
            className="rounded-full p-1 text-muted hover:bg-white/10 hover:text-white">
            <ChevronRight className={`size-4 transition ${open ? "rotate-90" : ""}`} />
          </button>
        )}
      </div>
      {has && open && (
        <ul className="my-1 space-y-2 border-l border-line pl-4">
          {node.children.map((c, i) => <Branch key={i} node={c} depth={depth + 1} byN={byN} />)}
        </ul>
      )}
    </li>
  );
}

/** A horizontal tree: the subject on the left, branches to the right. Fold any branch with its arrow. */
export function MindMap({ nodes, sources }: { nodes: MapNode[]; sources: Source[] }) {
  const byN = new Map(sources.map((s) => [s.n, s]));
  return (
    <div className="overflow-x-auto rounded-2xl border border-line p-5" role="tree" aria-label="Mind map">
      <ul className="space-y-3">{nodes.map((n, i) => <Branch key={i} node={n} depth={0} byN={byN} />)}</ul>
    </div>
  );
}
