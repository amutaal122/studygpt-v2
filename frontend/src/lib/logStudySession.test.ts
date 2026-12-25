import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./supabase", () => ({
  supabase: { auth: { getSession: async () => ({ data: { session: null } }) } },
  authConfigured: false,
}));

import { logStudySession } from "./api";

const fetchMock = vi.fn();
const flush = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockResolvedValue(new Response("{}", { status: 201 }));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("logStudySession", () => {
  it("skips sessions shorter than 5 seconds", async () => {
    logStudySession("quiz", 4.4);
    await flush();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("posts the activity, duration, start time and metadata", async () => {
    logStudySession("flashcards", 90, { deck_id: "d1" });
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/study-sessions$/);
    expect(init.method).toBe("POST");
    const body = JSON.parse(init.body);
    expect(body).toMatchObject({ activity_type: "flashcards", duration_seconds: 90, metadata: { deck_id: "d1" } });
    expect(Math.abs(Date.now() - 90_000 - Date.parse(body.started_at))).toBeLessThan(2000);
  });

  it("caps the duration at 24 hours", async () => {
    logStudySession("focus", 999_999);
    await flush();
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).duration_seconds).toBe(86400);
  });

  it("swallows network and server errors", async () => {
    fetchMock.mockRejectedValueOnce(new Error("offline"));
    expect(() => logStudySession("notes", 30)).not.toThrow();
    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 500 }));
    expect(() => logStudySession("notes", 30)).not.toThrow();
    await flush();
  });
});
