"use client";

import { Check, Copy, Link2, Loader2, Share2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { btnGhost, btnPrimary, errorMessage } from "./ui";
import { api, type ShareKind } from "@/lib/api";

/** Share a summary, note or deck as a read-only link. The popover loads the link state when opened. */
export function ShareButton({ kind, itemId }: { kind: ShareKind; itemId: string }) {
  const [open, setOpen] = useState(false);
  const [token, setToken] = useState<string | null | undefined>(undefined); // undefined = not loaded
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    api<{ token: string | null }>(`/shares/${kind}/${itemId}`)
      .then((r) => alive && setToken(r.token))
      .catch((e) => alive && setError(errorMessage(e)));
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { alive = false; document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open, kind, itemId]);

  const url = token ? `${window.location.origin}/s/${token}` : "";

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ token: string }>("/shares", { method: "POST", body: JSON.stringify({ kind, item_id: itemId }) });
      setToken(r.token);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function stop() {
    setBusy(true);
    setError(null);
    try {
      await api(`/shares/${kind}/${itemId}`, { method: "DELETE" });
      setToken(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setError("Could not copy. Select the link and copy it manually.");
    }
  }

  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="dialog" aria-label="Share" className={btnGhost}>
        <Share2 className="size-4" /><span className="hidden sm:inline">Share</span>
      </button>
      {open && (
        // Phones: a sheet along the bottom of the screen. Larger screens: a popover under the button.
        <div role="dialog" aria-label="Share"
          className="fixed inset-x-0 bottom-0 z-40 rounded-t-2xl border border-line bg-surface p-4 pb-[max(1rem,env(safe-area-inset-bottom))] text-sm shadow-xl sm:absolute sm:inset-x-auto sm:bottom-auto sm:right-0 sm:mt-2 sm:w-80 sm:rounded-2xl sm:pb-4">
          {token === undefined && !error ? <Loader2 className="mx-auto size-4 animate-spin text-muted" /> : token ? (
            <>
              <p className="mb-2 text-muted">Anyone with this link can view it and save a copy. They cannot edit yours.</p>
              <div className="flex gap-2">
                <input readOnly value={url} aria-label="Share link" onFocus={(e) => e.target.select()}
                  className="min-w-0 flex-1 rounded-xl border border-line bg-transparent px-3 py-2 text-xs outline-none" />
                <button onClick={copy} aria-label="Copy link" className={btnGhost}>{copied ? <Check className="size-4" /> : <Copy className="size-4" />}</button>
              </div>
              <button onClick={stop} disabled={busy} className="mt-3 text-xs text-red-300 hover:underline disabled:opacity-50 pointer-coarse:min-h-11">Stop sharing</button>
            </>
          ) : (
            <>
              <p className="mb-3 text-muted">Create a read-only link you can send to classmates. Who shared it is not shown.</p>
              <button onClick={create} disabled={busy} className={btnPrimary}>
                {busy ? <Loader2 className="size-4 animate-spin" /> : <Link2 className="size-4" />} Create link
              </button>
            </>
          )}
          {error && <p role="alert" className="mt-2 text-red-300">{error}</p>}
        </div>
      )}
    </div>
  );
}
