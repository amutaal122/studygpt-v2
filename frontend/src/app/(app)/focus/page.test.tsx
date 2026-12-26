import { act, fireEvent, render, screen } from "@testing-library/react";
import { Activity } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const logged: { minutes: number }[] = [];

vi.mock("@/lib/api", () => ({
  ApiError: class extends Error {},
  logStudySession: vi.fn(),
  api: vi.fn(async (path: string, init?: { body?: string }) => {
    if (path === "/focus") { logged.push(JSON.parse(init!.body!)); return {}; }
    if (path === "/focus/stats") return null;
    return [];
  }),
}));

import FocusPage from "./page";

const tree = (mode: "visible" | "hidden") => <Activity mode={mode}><FocusPage /></Activity>;
const wait = (seconds: number) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));
const press = (name: RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });

beforeEach(() => { vi.useFakeTimers(); logged.length = 0; });
afterEach(() => vi.useRealTimers());

describe("focus timer", () => {
  it("keeps time while the page is hidden and logs a finished session once", async () => {
    const view = render(tree("visible"));
    await press(/start/i);
    await wait(60);
    view.rerender(tree("hidden"));
    await wait(60);
    view.rerender(tree("visible"));
    expect(screen.getByText("23:00")).toBeInTheDocument();
    await wait(23 * 60);
    expect(logged).toHaveLength(1);
    view.rerender(tree("hidden"));
    view.rerender(tree("visible"));
    await wait(5);
    expect(logged).toHaveLength(1);
  });

  it("does not count a pause, and logs the whole focus time", async () => {
    render(tree("visible"));
    await press(/start/i);
    await wait(20 * 60);
    await press(/pause/i);
    await wait(60 * 60);
    expect(screen.getByText("05:00")).toBeInTheDocument();
    await press(/start/i);
    await wait(5 * 60);
    expect(logged).toEqual([expect.objectContaining({ minutes: 25 })]);
  });

  it("catches up after a throttled background tab", async () => {
    render(tree("visible"));
    await press(/start/i);
    vi.setSystemTime(Date.now() + 10 * 60 * 1000); // the clock moved, no ticks ran
    await wait(1);
    expect(screen.getByText(/^14:5\d$/)).toBeInTheDocument();
  });
});
