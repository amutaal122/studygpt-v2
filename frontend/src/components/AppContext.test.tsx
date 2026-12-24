import { act, fireEvent, render, renderHook, screen, within } from "@testing-library/react";
import { Activity } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", () => {
  class ApiError extends Error {
    constructor(public status: number, message: string, public upgrade = false) { super(message); }
  }
  const responses: Record<string, unknown> = {
    "/conversations": [{ id: "c1", title: "Cells", updated_at: "2026-12-01T00:00:00Z" }],
    "/me/usage": { plan: "free", tokens_used: 10 },
    "/me/preferences": { level: "university" },
  };
  return { ApiError, api: vi.fn(async (path: string) => responses[path]) };
});

// A plain <a> that does not try to navigate (jsdom cannot).
vi.mock("next/link", async () => {
  const { createElement } = await import("react");
  function MockLink({ href, onClick, children, ...rest }: React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
    return createElement("a", { ...rest, href, onClick: (e: React.MouseEvent<HTMLAnchorElement>) => { e.preventDefault(); onClick?.(e); } }, children);
  }
  return { default: MockLink };
});

import { api, ApiError } from "@/lib/api";
import { AppProvider, type BgTask, useApp, useBackgroundJob } from "./AppContext";
import { TaskTray } from "./TaskTray";

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

/** Lets every pending promise callback run (one macrotask turn, not a time delay). */
const flush = () => new Promise<void>((r) => setImmediate(r));
/** Lets the provider's mount requests land inside act. */
const settle = () => act(async () => { await flush(); });
const callsTo = (path: string) => vi.mocked(api).mock.calls.filter(([p]) => p === path).length;

beforeEach(() => { vi.mocked(api).mockClear(); });

const wrapper = ({ children }: { children: React.ReactNode }) => <AppProvider>{children}</AppProvider>;
async function renderApp() {
  const view = renderHook(() => useApp(), { wrapper });
  await settle();
  return view;
}

describe("AppProvider", () => {
  it("loads conversations, usage and the study level on mount", async () => {
    const { result } = await renderApp();
    expect(callsTo("/conversations")).toBe(1);
    expect(callsTo("/me/usage")).toBe(1);
    expect(callsTo("/me/preferences")).toBe(1);
    expect(result.current.conversations).toHaveLength(1);
    expect(result.current.usage).toMatchObject({ plan: "free" });
    expect(result.current.level).toBe("university");
    expect(result.current.tasks).toEqual([]);
  });
});

describe("startTask", () => {
  it("shows a running task, then marks it done with its link", async () => {
    const { result } = await renderApp();
    const job = deferred<string>();
    let handle!: { id: string; done: Promise<string> };
    act(() => { handle = result.current.startTask({ label: "Biology summary", run: () => job.promise, href: (id) => `/summaries/${id}` }); });
    expect(result.current.tasks).toEqual([{ id: handle.id, label: "Biology summary", status: "running" }]);

    const usageCalls = callsTo("/me/usage");
    await act(async () => { job.resolve("s1"); await flush(); });
    await expect(handle.done).resolves.toBe("s1");
    expect(result.current.tasks).toEqual([{ id: handle.id, label: "Biology summary", status: "done", href: "/summaries/s1" }]);
    expect(callsTo("/me/usage")).toBe(usageCalls + 1); // tokens were spent, so usage is refreshed
  });

  it("marks a failed task as an error with the server's message, and nobody has to catch `done`", async () => {
    const unhandled = vi.fn();
    process.on("unhandledRejection", unhandled);
    try {
      const { result } = await renderApp();
      const job = deferred<string>();
      let handle!: { id: string; done: Promise<string> };
      act(() => { handle = result.current.startTask({ label: "Quiz", run: () => job.promise, href: (id) => `/quizzes/${id}` }); });

      const err = new ApiError(429, "Daily limit reached");
      await act(async () => { job.reject(err); await flush(); }); // no handler of our own on `done` yet
      expect(unhandled).not.toHaveBeenCalled();
      expect(result.current.tasks).toEqual([{ id: handle.id, label: "Quiz", status: "error", error: "Daily limit reached" }]);
      await expect(handle.done).rejects.toBe(err); // callers that await it still see the failure
    } finally {
      process.off("unhandledRejection", unhandled);
    }
  });

  it("falls back to a generic message for errors that are not from the API", async () => {
    const { result } = await renderApp();
    const job = deferred<string>();
    act(() => { result.current.startTask({ label: "Deck", run: () => job.promise, href: (id) => `/decks/${id}` }); });
    await act(async () => { job.reject(new TypeError("Failed to fetch")); await flush(); });
    expect(result.current.tasks[0]).toMatchObject({ status: "error", error: "Something went wrong. Please try again." });
  });

  it("keeps 10 entries by dropping the oldest finished ones first", async () => {
    const { result } = await renderApp();
    const jobs = Array.from({ length: 12 }, () => deferred<string>());
    act(() => {
      for (let i = 0; i < 10; i++) result.current.startTask({ label: `Job ${i + 1}`, run: () => jobs[i].promise, href: () => "/" });
    });
    // Jobs 2-10 finish; job 1 is still running.
    await act(async () => { for (let i = 1; i < 10; i++) jobs[i].resolve("x"); await flush(); });
    act(() => {
      for (let i = 10; i < 12; i++) result.current.startTask({ label: `Job ${i + 1}`, run: () => jobs[i].promise, href: () => "/" });
    });
    const labels = result.current.tasks.map((t) => t.label);
    expect(labels).toHaveLength(10);
    expect(labels).toContain("Job 1"); // still running, so never dropped
    expect(labels).not.toContain("Job 2");
    expect(labels).not.toContain("Job 3");
  });

  it("never drops a job that is still running, even past 10", async () => {
    const { result } = await renderApp();
    act(() => {
      for (let i = 1; i <= 12; i++) result.current.startTask({ label: `Job ${i}`, run: () => new Promise<string>(() => {}), href: () => "/" });
    });
    expect(result.current.tasks).toHaveLength(12);
    expect(new Set(result.current.tasks.map((t) => t.id)).size).toBe(12);
  });

  it("dismissTask removes just that task", async () => {
    const { result } = await renderApp();
    let first = "";
    act(() => {
      first = result.current.startTask({ label: "A", run: () => new Promise<string>(() => {}), href: () => "/" }).id;
      result.current.startTask({ label: "B", run: () => new Promise<string>(() => {}), href: () => "/" });
    });
    act(() => result.current.dismissTask(first));
    expect(result.current.tasks.map((t) => t.label)).toEqual(["B"]);
  });

  it("asks before the tab closes only while a job is running", async () => {
    const { result } = await renderApp();
    const leave = () => {
      const e = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(e);
      return e.defaultPrevented;
    };
    expect(leave()).toBe(false);
    const job = deferred<string>();
    act(() => { result.current.startTask({ label: "Plan", run: () => job.promise, href: (id) => `/plans/${id}` }); });
    expect(leave()).toBe(true);
    await act(async () => { job.resolve("p1"); await flush(); });
    expect(leave()).toBe(false);
  });
});

type JobProps = { work: () => Promise<string>; onDone: (id: string) => void; onError: (message: string) => void };

function QuizButton({ work, onDone, onError }: JobProps) {
  const { busy, run } = useBackgroundJob();
  return (
    <button onClick={() => run({ label: "Quiz", work, href: (id: string) => `/quizzes/${id}`, onDone, onError })}>
      {busy ? "Making quiz…" : "Make quiz"}
    </button>
  );
}

function TaskList() {
  const { tasks } = useApp();
  return <output data-testid="tasks">{JSON.stringify(tasks)}</output>;
}

/** The provider stays mounted; `open` mounts or unmounts the page that started the job. */
function JobPage({ open, ...job }: JobProps & { open: boolean }) {
  return (
    <AppProvider>
      <TaskList />
      {open && <QuizButton {...job} />}
    </AppProvider>
  );
}

const tasksNow = (): BgTask[] => JSON.parse(screen.getByTestId("tasks").textContent ?? "[]");

describe("useBackgroundJob", () => {
  it("hands the result back and clears the tray entry while the page is open", async () => {
    const job = deferred<string>();
    const onDone = vi.fn();
    const onError = vi.fn();
    render(<JobPage open work={() => job.promise} onDone={onDone} onError={onError} />);
    await settle();

    fireEvent.click(screen.getByRole("button", { name: "Make quiz" }));
    expect(screen.getByRole("button", { name: "Making quiz…" })).toBeInTheDocument(); // busy
    expect(tasksNow()).toMatchObject([{ label: "Quiz", status: "running" }]);

    await act(async () => { job.resolve("q1"); await flush(); });
    expect(onDone).toHaveBeenCalledExactlyOnceWith("q1");
    expect(onError).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Make quiz" })).toBeInTheDocument(); // not busy
    expect(tasksNow()).toEqual([]);
  });

  it("reports a failure to the open page and clears the tray entry", async () => {
    const job = deferred<string>();
    const onDone = vi.fn();
    const onError = vi.fn();
    render(<JobPage open work={() => job.promise} onDone={onDone} onError={onError} />);
    await settle();

    fireEvent.click(screen.getByRole("button", { name: "Make quiz" }));
    await act(async () => { job.reject(new ApiError(503, "The model is busy")); await flush(); });
    expect(onError).toHaveBeenCalledExactlyOnceWith("The model is busy");
    expect(onDone).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Make quiz" })).toBeInTheDocument();
    expect(tasksNow()).toEqual([]);
  });

  it("keeps a finished job in the tray with its link when the page was left", async () => {
    const job = deferred<string>();
    const onDone = vi.fn();
    const onError = vi.fn();
    const view = render(<JobPage open work={() => job.promise} onDone={onDone} onError={onError} />);
    await settle();

    fireEvent.click(screen.getByRole("button", { name: "Make quiz" }));
    const [{ id }] = tasksNow();
    view.rerender(<JobPage open={false} work={() => job.promise} onDone={onDone} onError={onError} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(tasksNow()).toEqual([{ id, label: "Quiz", status: "running" }]);

    await act(async () => { job.resolve("q1"); await flush(); });
    expect(onDone).not.toHaveBeenCalled();
    expect(onError).not.toHaveBeenCalled();
    expect(tasksNow()).toEqual([{ id, label: "Quiz", status: "done", href: "/quizzes/q1" }]);
  });

  // Next (cacheComponents) keeps recent pages alive but hidden in <Activity>: state stays, effects are cleaned up.
  it("is not stuck on busy when the page was hidden while its job finished", async () => {
    const job = deferred<string>();
    const onDone = vi.fn();
    const page = (visible: boolean) => (
      <AppProvider>
        <TaskList />
        <Activity mode={visible ? "visible" : "hidden"}><QuizButton work={() => job.promise} onDone={onDone} onError={vi.fn()} /></Activity>
      </AppProvider>
    );
    const view = render(page(true));
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Make quiz" }));
    view.rerender(page(false));
    await act(async () => { job.resolve("q1"); await flush(); });
    view.rerender(page(true));
    await settle();
    expect(screen.getByRole("button", { name: "Make quiz" })).toBeInTheDocument(); // not "Making quiz…"
    expect(onDone).not.toHaveBeenCalled(); // it finished while hidden, so the tray has it
    expect(tasksNow()).toMatchObject([{ status: "done", href: "/quizzes/q1" }]);
  });

  it("keeps a failed job in the tray when the page was left", async () => {
    const job = deferred<string>();
    const onDone = vi.fn();
    const onError = vi.fn();
    const view = render(<JobPage open work={() => job.promise} onDone={onDone} onError={onError} />);
    await settle();

    fireEvent.click(screen.getByRole("button", { name: "Make quiz" }));
    view.rerender(<JobPage open={false} work={() => job.promise} onDone={onDone} onError={onError} />);
    await act(async () => { job.reject(new ApiError(503, "The model is busy")); await flush(); });
    expect(onError).not.toHaveBeenCalled();
    expect(tasksNow()).toMatchObject([{ label: "Quiz", status: "error", error: "The model is busy" }]);
  });
});

function StartSummary({ run }: { run: () => Promise<string> }) {
  const { startTask } = useApp();
  return <button onClick={() => { startTask({ label: "Biology summary", run, href: (id) => `/summaries/${id}` }); }}>Start summary</button>;
}

function TrayPage({ run }: { run: () => Promise<string> }) {
  return (
    <AppProvider>
      <StartSummary run={run} />
      <TaskTray />
    </AppProvider>
  );
}

const pill = () => document.querySelector<HTMLButtonElement>('[aria-controls="task-tray"]');
const trayList = () => document.getElementById("task-tray");
const inTray = () => within(trayList() as HTMLElement);

describe("TaskTray", () => {
  it("is hidden with no jobs, says it is working, then opens itself with an Open link when ready", async () => {
    const job = deferred<string>();
    render(<TrayPage run={() => job.promise} />);
    await settle();
    expect(pill()).toBeNull();
    expect(trayList()).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Start summary" }));
    expect(pill()).toHaveTextContent("1 working");
    expect(pill()).toHaveAttribute("aria-expanded", "false");
    expect(trayList()).toBeNull();

    await act(async () => { job.resolve("s9"); await flush(); });
    expect(pill()).toHaveTextContent("1 ready");
    expect(pill()).toHaveAttribute("aria-expanded", "true");
    expect(trayList()).toBeVisible();
    expect(inTray().getByRole("link", { name: "Open" })).toHaveAttribute("href", "/summaries/s9");

    fireEvent.click(inTray().getByRole("button", { name: "Dismiss Biology summary" }));
    expect(pill()).toBeNull();
    expect(trayList()).toBeNull();
  });

  it("clears the job when its Open link is followed", async () => {
    const job = deferred<string>();
    render(<TrayPage run={() => job.promise} />);
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Start summary" }));
    await act(async () => { job.resolve("s9"); await flush(); });

    fireEvent.click(inTray().getByRole("link", { name: "Open" }));
    expect(pill()).toBeNull();
  });

  it("shows a failed job's message with Dismiss but no Open link", async () => {
    const job = deferred<string>();
    render(<TrayPage run={() => job.promise} />);
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Start summary" }));
    await act(async () => { job.reject(new ApiError(429, "Daily limit reached")); await flush(); });

    expect(trayList()).toBeVisible();
    expect(inTray().getByText("Daily limit reached")).toBeInTheDocument();
    expect(inTray().queryByRole("link", { name: "Open" })).toBeNull();
    expect(inTray().getByRole("button", { name: "Dismiss Biology summary" })).toBeInTheDocument();
  });

  it("counts running and finished jobs together", async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const runs = [first, second];
    render(<TrayPage run={() => (runs.shift() as ReturnType<typeof deferred<string>>).promise} />);
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Start summary" }));
    fireEvent.click(screen.getByRole("button", { name: "Start summary" }));
    expect(pill()).toHaveTextContent("2 working");

    await act(async () => { first.resolve("s1"); await flush(); });
    expect(pill()).toHaveTextContent("1 working · 1 ready");
  });

  it("closes on Escape and stays closed for jobs already seen", async () => {
    const job = deferred<string>();
    render(<TrayPage run={() => job.promise} />);
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Start summary" }));
    await act(async () => { job.resolve("s9"); await flush(); });
    expect(trayList()).toBeVisible();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(trayList()).toBeNull();
    expect(pill()).toHaveTextContent("1 ready");

    fireEvent.click(pill() as HTMLButtonElement); // open it again by hand
    expect(trayList()).toBeVisible();
  });
});
