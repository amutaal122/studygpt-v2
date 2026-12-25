"use client";

import { lazy, Suspense } from "react";
import type { Source } from "@/lib/api";

type Props = { text: string; sources: Source[] };

/** The text as it is: shown while the renderer loads, and for good in a browser that cannot run it. */
export function PlainText({ text }: Props) {
  return <div className="md whitespace-pre-wrap" dir="auto">{text}</div>;
}

// Loaded only when there is something to render, so other pages stay small. One of its libraries uses a kind of
// regular expression that Safari before 16.4 cannot parse; there the import fails and plain text is used.
const Body = lazy(() => import("./MarkdownBody").catch(() => ({ default: PlainText })));

export function Markdown(props: Props) {
  return (
    <Suspense fallback={<PlainText {...props} />}>
      <Body {...props} />
    </Suspense>
  );
}
