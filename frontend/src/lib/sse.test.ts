import { afterEach, describe, expect, it, vi } from "vitest";
import { sseStream } from "./api";

vi.mock("./supabase", () => ({ supabase: { auth: { getSession: async () => ({ data: { session: { access_token: "t" } } }) } } }));

function streamOf(chunks: string[]): Response {
  const enc = new TextEncoder();
  const body = new ReadableStream({
    start(c) {
      for (const ch of chunks) c.enqueue(enc.encode(ch));
      c.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

async function collect(res: Response) {
  vi.stubGlobal("fetch", vi.fn(async () => res));
  const out: unknown[] = [];
  for await (const ev of sseStream("/chat", {}, new AbortController().signal)) out.push(ev);
  return out;
}

afterEach(() => vi.unstubAllGlobals());

describe("sseStream", () => {
  it("parses events split across network chunks, including inside a line", async () => {
    const out = await collect(streamOf(['event: token\ndata: {"te', 'xt":"Hi"}\n\nevent: done\ndata: {"ok":true}\n\n']));
    expect(out).toEqual([{ event: "token", data: { text: "Hi" } }, { event: "done", data: { ok: true } }]);
  });
  it("accepts CRLF line endings and keeps non-ASCII text intact", async () => {
    const out = await collect(streamOf(['event: token\r\ndata: {"text":"سلام"}\r\n\r\n']));
    expect(out).toEqual([{ event: "token", data: { text: "سلام" } }]);
  });
  it("skips a malformed event instead of breaking the stream", async () => {
    const out = await collect(streamOf(["event: token\ndata: {oops\n\n", 'event: done\ndata: {"ok":1}\n\n']));
    expect(out).toEqual([{ event: "done", data: { ok: 1 } }]);
  });
  it("turns an HTTP error into a readable ApiError", async () => {
    const res = new Response(JSON.stringify({ detail: { message: "Monthly limit reached", upgrade: true } }), { status: 429 });
    vi.stubGlobal("fetch", vi.fn(async () => res));
    await expect((async () => { for await (const _ of sseStream("/chat", {}, new AbortController().signal)) void _; })())
      .rejects.toMatchObject({ status: 429, message: "Monthly limit reached", upgrade: true });
  });
  it("reports an unreachable server", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("failed"); }));
    await expect((async () => { for await (const _ of sseStream("/chat", {}, new AbortController().signal)) void _; })())
      .rejects.toMatchObject({ status: 0 });
  });
});
