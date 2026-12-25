import { afterEach, describe, expect, it, vi } from "vitest";
import { api, SIGNED_OUT } from "./api";

const res = (status: number, body: unknown = {}) => new Response(status === 204 ? null : JSON.stringify(body), { status });

afterEach(() => vi.unstubAllGlobals());

describe("expired sign-in", () => {
  it("renews once for requests that fail together, then repeats them", async () => {
    const calls: string[] = [];
    let renewed = false;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
      calls.push(new URL(url).pathname);
      expect(init.credentials).toBe("include");
      if (url.endsWith("/auth/refresh")) { renewed = true; return res(204); }
      return renewed ? res(200, { ok: true }) : res(401);
    }));
    await expect(Promise.all([api("/a"), api("/b")])).resolves.toEqual([{ ok: true }, { ok: true }]);
    expect(calls.filter((c) => c === "/auth/refresh")).toHaveLength(1);
  });

  it("signs out and stops when it cannot be renewed: no loop", async () => {
    const out = vi.fn();
    window.addEventListener(SIGNED_OUT, out);
    const fetch = vi.fn(async () => res(401));
    vi.stubGlobal("fetch", fetch);
    await expect(api("/a")).rejects.toMatchObject({ status: 401 });
    expect(fetch).toHaveBeenCalledTimes(2); // the request and one renewal
    expect(out).toHaveBeenCalledTimes(1);
    window.removeEventListener(SIGNED_OUT, out);
  });
});
