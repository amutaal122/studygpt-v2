export function ComingSoon({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex h-full flex-col items-center justify-center px-6 text-center">
      <h1 className="mb-2 text-2xl font-medium">{title}</h1>
      <p className="max-w-md text-muted">{children}</p>
      <p className="mt-4 rounded-full border border-line px-3 py-1 text-xs text-muted">Screen coming next</p>
    </div>
  );
}
