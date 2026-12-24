// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { canNotify, captureInstallPrompt, clearInstallPrompt, installPrompt, isIos, isStandalone, pathFromMessage, promptInstall, registerServiceWorker, safeAppPath, showNotification } from "./pwa";

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1";
const IPAD_DESKTOP = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15";
const ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Mobile Safari/537.36";

function fakePrompt(outcome: "accepted" | "dismissed") {
  const e = new Event("beforeinstallprompt", { cancelable: true }) as Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };
  e.prompt = vi.fn(async () => {});
  e.userChoice = Promise.resolve({ outcome });
  return e;
}

function setMatchMedia(matches: (q: string) => boolean) {
  Object.defineProperty(window, "matchMedia", { configurable: true, value: (q: string) => ({ matches: matches(q), media: q }) });
}

afterEach(() => {
  clearInstallPrompt();
  // @ts-expect-error test cleanup
  delete window.matchMedia;
  vi.unstubAllGlobals();
});

describe("isIos", () => {
  it("knows iPhones, iPads asking for the desktop site, and not Android or Macs", () => {
    expect(isIos(IPHONE)).toBe(true);
    expect(isIos(IPAD_DESKTOP, 5)).toBe(true);
    expect(isIos(IPAD_DESKTOP, 0)).toBe(false); // a real Mac
    expect(isIos(ANDROID)).toBe(false);
  });
});

describe("isStandalone", () => {
  it("is true only when running as the installed app", () => {
    setMatchMedia(() => false);
    expect(isStandalone()).toBe(false);
    setMatchMedia((q) => q === "(display-mode: standalone)");
    expect(isStandalone()).toBe(true);
  });
});

describe("safeAppPath", () => {
  it("keeps links inside the app and refuses anything else", () => {
    expect(safeAppPath("/summaries/abc")).toBe("/summaries/abc");
    expect(safeAppPath("/quiz?id=1")).toBe("/quiz?id=1");
    expect(safeAppPath("https://evil.example")).toBe("/");
    expect(safeAppPath("//evil.example")).toBe("/");
    expect(safeAppPath("/\\evil.example")).toBe("/");
    expect(safeAppPath("javascript:alert(1)")).toBe("/");
    expect(safeAppPath("/\t/evil.example")).toBe("/"); // browsers drop the tab and see //evil.example
    expect(safeAppPath("/\n/evil.example")).toBe("/");
    expect(safeAppPath(undefined)).toBe("/");
  });
});

describe("pathFromMessage", () => {
  it("reads only the service worker's open message, with a safe path", () => {
    expect(pathFromMessage({ type: "studygpt:open", url: "/notes/1" })).toBe("/notes/1");
    expect(pathFromMessage({ type: "studygpt:open", url: "https://evil.example" })).toBe("/");
    expect(pathFromMessage({ type: "studygpt:open" })).toBe("/");
    expect(pathFromMessage({ type: "other", url: "/notes/1" })).toBeNull();
    expect(pathFromMessage("studygpt:open")).toBeNull();
    expect(pathFromMessage(null)).toBeNull();
  });
});

describe("registerServiceWorker", () => {
  it("in development removes a worker and caches left by a production build", async () => {
    const unregister = vi.fn(async () => true);
    const register = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, serviceWorker: { getRegistrations: async () => [{ unregister }], register } });
    const del = vi.fn(async () => true);
    vi.stubGlobal("caches", { keys: async () => ["studygpt-static-v1", "other-app"], delete: del });
    await expect(registerServiceWorker()).resolves.toBeNull(); // tests run with NODE_ENV=test
    expect(unregister).toHaveBeenCalledTimes(1);
    expect(del).toHaveBeenCalledWith("studygpt-static-v1");
    expect(del).not.toHaveBeenCalledWith("other-app");
    expect(register).not.toHaveBeenCalled();
  });
});

describe("install prompt", () => {
  it("is held until used once, and tells listeners", async () => {
    const seen = vi.fn();
    const stop = installPrompt.subscribe(seen);
    const e = fakePrompt("accepted");
    captureInstallPrompt(e);
    expect(e.defaultPrevented).toBe(true);
    expect(installPrompt.get()).toBe(e);
    expect(seen).toHaveBeenCalledTimes(1);

    await expect(promptInstall()).resolves.toBe(true);
    expect(e.prompt).toHaveBeenCalledTimes(1);
    expect(installPrompt.get()).toBeNull(); // the browser allows one use
    await expect(promptInstall()).resolves.toBe(false);
    stop();
  });

  it("reports a dismissed dialog", async () => {
    captureInstallPrompt(fakePrompt("dismissed"));
    await expect(promptInstall()).resolves.toBe(false);
  });
});

describe("notifications", () => {
  it("are off without the Notification API, on for desktop, and on for phones once the service worker is in control", () => {
    expect(canNotify()).toBe(false); // jsdom has no Notification
    vi.stubGlobal("Notification", Object.assign(vi.fn(), { permission: "granted" }));
    setMatchMedia(() => false); // a phone
    expect(canNotify()).toBe(false);
    setMatchMedia((q) => q === "(pointer: fine)"); // a desktop
    expect(canNotify()).toBe(true);
    setMatchMedia(() => false);
    vi.stubGlobal("navigator", { ...navigator, serviceWorker: { controller: {} } });
    expect(canNotify()).toBe(true);
  });

  it("go through the service worker when it controls the page, with a safe link", async () => {
    const Notif = Object.assign(vi.fn(), { permission: "granted" });
    vi.stubGlobal("Notification", Notif);
    const reg = { showNotification: vi.fn(async () => {}) };
    vi.stubGlobal("navigator", { ...navigator, serviceWorker: { controller: {}, getRegistration: async () => reg } });
    await showNotification("Ready", "Brief summary is ready.", "https://evil.example", "studygpt-t7");
    expect(reg.showNotification).toHaveBeenCalledWith("Ready", expect.objectContaining({ body: "Brief summary is ready.", tag: "studygpt-t7", data: { url: "/" } }));
    expect(Notif).not.toHaveBeenCalled();
  });

  it("are not shown without permission", async () => {
    const Notif = Object.assign(vi.fn(), { permission: "default" });
    vi.stubGlobal("Notification", Notif);
    setMatchMedia((q) => q === "(pointer: fine)");
    await showNotification("Ready", "x", "/");
    expect(Notif).not.toHaveBeenCalled();
  });
});
