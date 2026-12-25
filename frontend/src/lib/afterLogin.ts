// Remember where to go after signing in (a public share page), so "Save a copy" can bring the student back.
const KEY = "studygpt.afterLogin";
const SAFE = /^\/(s|shared\/deck)\/[A-Za-z0-9_-]+$/; // same-site share pages only: never an open redirect

export function rememberAfterLogin(path: string): void {
  try {
    if (SAFE.test(path)) sessionStorage.setItem(KEY, path);
  } catch {}
}

export function takeAfterLogin(): string {
  try {
    const p = sessionStorage.getItem(KEY);
    sessionStorage.removeItem(KEY);
    if (p && SAFE.test(p)) return p;
  } catch {}
  return "/";
}
