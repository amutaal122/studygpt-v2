import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AudioOverview } from "./AudioOverview";

const SCRIPT = "**Alex:** Mitochondria make ATP [1].\n\n**Sam:** So they power the cell?\n\n**Alex:** Yes, and ribosomes build proteins [2].";
const src = (n: number) => ({ n, document_id: "d", chunk_id: "c", filename: `file${n}.txt`, page: n, heading: null, snippet: "" });

type Utt = { text: string; voice?: { name: string }; pitch: number; rate: number; lang: string; onend?: () => void; onerror?: (e: { error: string }) => void };
let spoken: Utt[];
let synth: { speak: ReturnType<typeof vi.fn>; cancel: ReturnType<typeof vi.fn>; getVoices: () => unknown[]; addEventListener: () => void; removeEventListener: () => void };

beforeEach(() => {
  spoken = [];
  synth = {
    speak: vi.fn((u: Utt) => { spoken.push(u); }),
    cancel: vi.fn(),
    getVoices: () => [
      { name: "Microsoft David", lang: "en-US", default: true, voiceURI: "david" },
      { name: "Microsoft Zira", lang: "en-US", default: false, voiceURI: "zira" },
    ],
    addEventListener: () => {},
    removeEventListener: () => {},
  };
  vi.stubGlobal("speechSynthesis", synth);
  vi.stubGlobal("SpeechSynthesisUtterance", class { text: string; pitch = 1; rate = 1; lang = ""; voice?: unknown; onend?: () => void; onerror?: () => void; constructor(t: string) { this.text = t; } });
  Object.defineProperty(navigator, "language", { configurable: true, value: "en-US" });
});
afterEach(() => vi.unstubAllGlobals());

const last = () => spoken[spoken.length - 1];
const finish = () => act(() => { last().onend?.(); });

describe("AudioOverview", () => {
  it("shows the transcript with hosts and citations", () => {
    render(<AudioOverview content={SCRIPT} sources={[src(1), src(2)]} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByRole("button", { name: "Play from line 2 (Sam)" })).toBeTruthy();
    expect(screen.getByText(/Line 1 of 3/)).toBeTruthy();
  });

  it("plays line by line in two voices, without the citation numbers, then stops at the end", () => {
    render(<AudioOverview content={SCRIPT} sources={[src(1), src(2)]} />);
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    expect(last().text).toBe("Mitochondria make ATP .");
    expect(last().voice?.name).toBe("Microsoft David");
    expect(screen.getByText("Alex is speaking")).toBeTruthy();

    finish();
    expect(last().text).toBe("So they power the cell?");
    expect(last().voice?.name).toBe("Microsoft Zira");
    expect(screen.getByText(/Line 2 of 3/)).toBeTruthy();

    finish();
    finish();
    expect(spoken).toHaveLength(3);
    expect(screen.getByRole("button", { name: "Play" })).toBeTruthy(); // finished: back to the start
  });

  it("pauses, resumes the same line, jumps to any line, and changes speed", () => {
    render(<AudioOverview content={SCRIPT} sources={[]} />);
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(synth.cancel).toHaveBeenCalled();
    const before = spoken.length;
    spoken[0].onend?.(); // a cancelled line ending late must not move on
    expect(spoken).toHaveLength(before);

    fireEvent.click(screen.getByRole("button", { name: "Play from line 3 (Alex)" }));
    expect(last().text).toBe("Yes, and ribosomes build proteins .");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "1.5" } });
    expect(last().rate).toBe(1.5);
    expect(last().text).toBe("Yes, and ribosomes build proteins ."); // same line, new speed
    fireEvent.click(screen.getByRole("button", { name: "Previous line" }));
    expect(last().text).toBe("So they power the cell?");
  });

  it("stops talking when the page closes", () => {
    const { unmount } = render(<AudioOverview content={SCRIPT} sources={[]} />);
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    synth.cancel.mockClear();
    unmount();
    expect(synth.cancel).toHaveBeenCalled();
  });

  it("without speech support it still shows the transcript", () => {
    vi.unstubAllGlobals();
    // @ts-expect-error jsdom: remove the API entirely
    delete window.speechSynthesis;
    render(<AudioOverview content={SCRIPT} sources={[]} />);
    expect(screen.getByText(/cannot read aloud/)).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });
});
