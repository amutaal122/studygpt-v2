import type { Metadata } from "next";
import { Suspense } from "react";

// Shared pages are reachable only by their link: keep them out of search engines.
export const metadata: Metadata = { title: "Shared on StudyGPT", robots: { index: false, follow: false } };

// The token is only known at request time, so the page (which reads it with useParams) renders inside Suspense.
export default function SharedLayout({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<div className="p-16 text-center text-sm text-muted" role="status">Loading…</div>}>{children}</Suspense>;
}
