import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Activity } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

let pathname = "/";
const sent: { conversation_id: string | null }[] = [];
let signal: AbortSignal | undefined;
let hold = false; // keep the answer streaming

vi.mock("next/navigation", () => ({ usePathname: () => pathname, useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/components/AppContext", () => ({
  useApp: () => ({ refreshConversations: () => {}, refreshUsage: () => {}, level: null, setLevel: async () => {} }),
}));
vi.mock("@/components/TodayPanel", () => ({ TodayPanel: () => null }));
vi.mock("@/lib/api", () => ({
  ApiError: class extends Error {},
  api: vi.fn(async () => []),
  createHighlight: vi.fn(),
  streamGuide: vi.fn(),
  streamChat: async function* (body: { conversation_id: string | null }, s: AbortSignal) {
    sent.push(body);
    signal = s;
    yield { event: "meta", data: { conversation_id: "c1" } };
    if (hold) await new Promise(() => {});
  },
}));

import Home from "./page";

const ask = (text: string) => {
  fireEvent.change(screen.getByLabelText("Message"), { target: { value: text } });
  fireEvent.click(screen.getByLabelText("Send message"));
};

beforeEach(() => {
  pathname = "/";
  sent.length = 0;
  hold = false;
  window.history.replaceState(null, "", "/");
  Element.prototype.scrollIntoView = () => {};
});

describe("New chat", () => {
  it("starts a fresh conversation after one was started on /", async () => {
    const view = render(<Home />);
    ask("first question");
    await waitFor(() => expect(window.location.pathname).toBe("/c/c1"));
    pathname = "/c/c1";
    view.rerender(<Home />);
    expect(screen.getByText("first question")).toBeInTheDocument();

    pathname = "/"; // the New chat link
    view.rerender(<Home />);
    expect(screen.queryByText("first question")).not.toBeInTheDocument();

    ask("second question");
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1].conversation_id).toBeNull();
  });
});

describe("leaving a chat that is still answering", () => {
  it("keeps the request while the page is only hidden, and stops it once the chat is removed", async () => {
    hold = true;
    const tree = (mode: "visible" | "hidden") => <Activity mode={mode}><Home /></Activity>;
    const view = render(tree("visible"));
    ask("long question");
    await waitFor(() => expect(signal).toBeDefined());
    pathname = "/c/c1"; // the first reply moved the address
    view.rerender(tree("visible"));
    view.rerender(tree("hidden"));
    expect(signal!.aborted).toBe(false);
    view.rerender(tree("visible"));
    expect(signal!.aborted).toBe(false);
    view.unmount();
    expect(signal!.aborted).toBe(true);
  });
});
