import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: { path: string; method: string }[] = [];
let failDelete: { status: number; message: string } | null = null;
const docs = [
  { id: "a", filename: "a.txt", status: "ready" },
  { id: "b", filename: "b.txt", status: "ready" },
];

vi.mock("./api", async () => {
  class ApiError extends Error {
    constructor(public status: number, message: string) { super(message); }
  }
  return {
    ApiError,
    api: vi.fn(async (path: string, init: { method?: string } = {}) => {
      calls.push({ path, method: init.method ?? "GET" });
      if (init.method === "DELETE" && failDelete) throw new ApiError(failDelete.status, failDelete.message);
      return path === "/documents" ? docs : undefined;
    }),
  };
});

import { useDocuments } from "./useDocuments";

beforeEach(() => { calls.length = 0; failDelete = null; });

describe("useDocuments.remove", () => {
  it("deletes on the server and drops the row", async () => {
    const { result } = renderHook(() => useDocuments());
    await waitFor(() => expect(result.current.docs).toHaveLength(2));
    let ok = false;
    await act(async () => { ok = await result.current.remove("a"); });
    expect(ok).toBe(true);
    expect(calls).toContainEqual({ path: "/documents/a", method: "DELETE" });
    expect(result.current.docs.map((d) => d.id)).toEqual(["b"]);
  });
  it("treats an already-deleted document (404) as removed", async () => {
    failDelete = { status: 404, message: "Document not found" };
    const { result } = renderHook(() => useDocuments());
    await waitFor(() => expect(result.current.docs).toHaveLength(2));
    await act(async () => { await result.current.remove("a"); });
    expect(result.current.docs.map((d) => d.id)).toEqual(["b"]);
    expect(result.current.error).toBeNull();
  });
  it("keeps the row and shows the error when the server refuses", async () => {
    failDelete = { status: 500, message: "boom" };
    const { result } = renderHook(() => useDocuments());
    await waitFor(() => expect(result.current.docs).toHaveLength(2));
    let ok = true;
    await act(async () => { ok = await result.current.remove("a"); });
    expect(ok).toBe(false);
    expect(result.current.docs).toHaveLength(2);
    expect(result.current.error).toBe("boom");
  });
});
