"use client";

import { Download, Share, WifiOff, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useOffline } from "next/offline";
import { useEffect, useState, useSyncExternalStore } from "react";
import { captureInstallPrompt, clearInstallPrompt, installPrompt, isIos, isStandalone, pathFromMessage, promptInstall, registerServiceWorker } from "@/lib/pwa";

// Catch the install event as early as possible: it can fire before any component mounts.
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", captureInstallPrompt);
  window.addEventListener("appinstalled", clearInstallPrompt);
}

const never = () => () => {};

/** Registers the service worker, and opens what a tapped notification points to. Renders nothing. */
export function PwaSetup() {
  const router = useRouter();
  useEffect(() => { void registerServiceWorker(); }, []);
  useEffect(() => {
    const sw = typeof navigator !== "undefined" ? navigator.serviceWorker : undefined;
    if (!sw) return;
    // In-app navigation, not a reload: jobs still running in the tray keep going.
    const onMessage = (e: MessageEvent) => {
      const path = pathFromMessage(e.data);
      if (path) router.push(path);
    };
    sw.addEventListener("message", onMessage);
    return () => sw.removeEventListener("message", onMessage);
  }, [router]);
  return null;
}

/** "Install app" in the sidebar: the browser's dialog where it exists, Add to Home Screen steps on iPhone/iPad. */
export function InstallButton() {
  const prompt = useSyncExternalStore(installPrompt.subscribe, installPrompt.get, () => null);
  const ios = useSyncExternalStore(never, () => isIos(navigator.userAgent, navigator.maxTouchPoints), () => false);
  const installed = useSyncExternalStore(never, isStandalone, () => true);
  const [help, setHelp] = useState(false);

  if (installed || (!prompt && !ios)) return null;

  const btn = "flex w-full items-center gap-3 rounded-lg px-3 py-2 text-[15px] transition hover:bg-white/10 pointer-coarse:min-h-11";
  if (prompt) {
    return <button onClick={() => void promptInstall()} className={btn}><Download className="size-5" /> Install app</button>;
  }
  return (
    <div>
      <button onClick={() => setHelp((h) => !h)} aria-expanded={help} className={btn}><Download className="size-5" /> Install app</button>
      {help && (
        <p role="note" className="mx-3 mb-1 rounded-lg border border-line px-3 py-2 text-xs text-muted">
          Tap <Share className="inline size-3.5 align-text-bottom" aria-label="Share" /> Share in your browser, then <b className="text-white">Add to Home Screen</b>.
          StudyGPT then opens like an app and can tell you when a job is ready.
        </p>
      )}
    </div>
  );
}

/** A bar while the connection is down. Next retries page loads by itself when it comes back. */
export function OfflineBanner() {
  const offline = useOffline();
  const [hidden, setHidden] = useState(false);
  const [lastOffline, setLastOffline] = useState(offline);
  if (offline !== lastOffline) { setLastOffline(offline); setHidden(false); } // show again on each new drop
  if (!offline || hidden) return null;
  return (
    <div role="status" className="flex shrink-0 items-center gap-2 border-t border-amber-500/30 bg-[#2a2208] px-4 py-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] text-sm text-amber-100 print:hidden">
      <WifiOff className="size-4 shrink-0" />
      <span className="flex-1">You are offline. Pages load again by themselves when you reconnect; AI answers need a connection.</span>
      <button onClick={() => setHidden(true)} aria-label="Hide offline notice" className="rounded-full p-1 hover:bg-white/10 pointer-coarse:p-3.5"><X className="size-4" /></button>
    </div>
  );
}
