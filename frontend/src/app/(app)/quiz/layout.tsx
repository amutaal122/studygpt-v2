import { Suspense } from "react";

// The quiz page reads ?id= with useSearchParams, which is only known in the browser, so it renders inside Suspense.
export default function QuizLayout({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<div className="p-16 text-center text-sm text-muted" role="status">Loading…</div>}>{children}</Suspense>;
}
