/**
 * Installable app (PWA) helpers: service worker registration, the browser's install prompt,
 * and notifications that also work on phones (through the service worker).
 */

/** The event Chromium browsers fire when the app can be installed. Not in the DOM types yet. */
export interface InstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

/** iPhone/iPad Safari never fires the install event: students add the app from the Share menu instead. */
export function isIos(ua: string, maxTouchPoints = 0): boolean {
  if (/iPad|iPhone|iPod/.test(ua)) return true;
  return /Macintosh/.test(ua) && maxTouchPoints > 1; // iPadOS asks for the desktop site by default
}

/** True when running as the installed app (home screen / app window), not in a browser tab. */
export function isStandalone(): boolean {
  if (typeof window === "undefined") return false;
  const nav = navigator as Navigator & { standalone?: boolean };
  return window.matchMedia?.("(display-mode: standalone)").matches === true || nav.standalone === true;
}

/** Only links inside this app may be opened from a notification. Tabs, newlines and backslashes are refused:
 *  browsers drop or rewrite them, which can turn "/\t/evil.example" into another site. */
export function safeAppPath(url: string | undefined): string {
  return url && url.startsWith("/") && !url.startsWith("//") && !/[\u0000-\u001f\u007f\\]/.test(url) ? url : "/";
}

/** Messages the service worker sends to an open window. */
export const OPEN_MESSAGE = "studygpt:open";
export function pathFromMessage(data: unknown): string | null {
  if (!data || typeof data !== "object" || (data as { type?: unknown }).type !== OPEN_MESSAGE) return null;
  const url = (data as { url?: unknown }).url;
  return safeAppPath(typeof url === "string" ? url : undefined);
}

// --- the install prompt, kept outside React so it is caught even before any component mounts ---
let deferred: InstallPromptEvent | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function captureInstallPrompt(e: Event) {
  e.preventDefault(); // keep the browser's mini-bar away; we show our own button
  deferred = e as InstallPromptEvent;
  emit();
}

export function clearInstallPrompt() {
  deferred = null;
  emit();
}

export const installPrompt = {
  subscribe(l: () => void) { listeners.add(l); return () => { listeners.delete(l); }; },
  get: () => deferred,
};

/** Shows the browser's install dialog. Returns true if the student installed the app. */
export async function promptInstall(): Promise<boolean> {
  const e = deferred;
  if (!e) return false;
  clearInstallPrompt(); // the event can only be used once
  await e.prompt();
  return (await e.userChoice).outcome === "accepted";
}

/** Registers /sw.js in production builds. In development it removes any worker a production build on the same
 *  address left behind, so the dev server's fresh files are never hidden behind an old cache. */
export async function registerServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) return null;
  try {
    if (process.env.NODE_ENV !== "production") {
      const regs = await navigator.serviceWorker.getRegistrations();
      await Promise.all(regs.map((r) => r.unregister()));
      if ("caches" in window) {
        const keys = await caches.keys();
        await Promise.all(keys.filter((k) => k.startsWith("studygpt-")).map((k) => caches.delete(k)));
      }
      return null;
    }
    return await navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" });
  } catch {
    return null; // e.g. plain http on a LAN address: the app still works, just not installable
  }
}

/** Notifications work on desktop browsers, and on phones once the service worker controls the page. */
export function canNotify(): boolean {
  if (typeof window === "undefined" || !("Notification" in window)) return false;
  if (navigator.serviceWorker?.controller) return true;
  return window.matchMedia?.("(pointer: fine)").matches === true;
}

/** Shows a notification; tapping it opens `url` in the app. Quietly does nothing if it is not allowed.
 *  `tag` should be unique per job, so a second job finishing does not silently replace the first one's notice. */
export async function showNotification(title: string, body: string, url?: string, tag = "studygpt"): Promise<void> {
  if (!canNotify() || Notification.permission !== "granted") return;
  const options: NotificationOptions = { body, tag, icon: "/icons/icon-192.png", data: { url: safeAppPath(url) } };
  try {
    const reg = navigator.serviceWorker?.controller ? await navigator.serviceWorker.getRegistration() : undefined;
    if (reg) { await reg.showNotification(title, options); return; }
    new Notification(title, options);
  } catch { /* the task tray still shows it */ }
}
