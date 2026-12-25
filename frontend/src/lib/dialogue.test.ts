import { describe, expect, it } from "vitest";
import { minutes, parseDialogue, pickVoices } from "./dialogue";

const v = (name: string, lang = "en-US", isDefault = false) => ({ name, lang, default: isDefault, voiceURI: name });

describe("parseDialogue", () => {
  it("splits the saved script into hosts' lines, spoken without citations or markdown", () => {
    const turns = parseDialogue("**Alex:** Mitochondria make **ATP** [1].\n\n**Sam:** So they power the cell?\n\nA loose paragraph [2].\n\n**Alex:** Yes [1][2].");
    expect(turns.map((t) => t.speaker)).toEqual(["Alex", "Sam", "Alex"]);
    expect(turns[0].text).toBe("Mitochondria make **ATP** [1]."); // markdown kept for the transcript
    expect(turns[0].spoken).toBe("Mitochondria make ATP ."); // clean text for the voice
    expect(turns[1].text).toBe("So they power the cell?\n\nA loose paragraph [2]."); // joins the turn before it
  });

  it("ignores text before the first host and empty lines", () => {
    expect(parseDialogue("Intro text\n\n**Sam:** \n\n**Alex:** Hi.")).toEqual([{ speaker: "Alex", text: "Hi.", spoken: "Hi." }]);
  });

  it("estimates listening time, faster at a higher speed", () => {
    const turns = parseDialogue(Array.from({ length: 31 }, () => "**Alex:** " + "word ".repeat(10)).join("\n\n"));
    expect(minutes(turns)).toBe(2);
    expect(minutes(turns, 2)).toBe(1);
    expect(minutes([])).toBe(1);
  });
});

describe("pickVoices", () => {
  it("gives the hosts two different people in the right language", () => {
    const h = pickVoices([v("Microsoft Zira - English (United States)"), v("Google Deutsch", "de-DE"), v("Microsoft David - English (United States)")], "en-US");
    expect(h.Alex.voice?.name).toMatch(/David/);
    expect(h.Sam.voice?.name).toMatch(/Zira/);
    expect(h.Alex.pitch).toBe(h.Sam.pitch);
  });

  it("prefers the exact region, and Android-style language codes work", () => {
    const h = pickVoices([v("English India", "en_IN"), v("English US", "en_US"), v("English UK", "en-GB")], "en-US");
    expect(h.Alex.voice?.name).toBe("English US");
    expect(h.Sam.voice).toBeDefined();
    expect(h.Sam.voice?.name).not.toBe("English US");
  });

  it("with one voice, the hosts differ by pitch; with none, the browser default is used", () => {
    const one = pickVoices([v("Urdu", "ur-PK")], "ur-PK");
    expect(one.Alex.voice?.name).toBe("Urdu");
    expect(one.Sam.voice?.name).toBe("Urdu");
    expect(one.Sam.pitch).toBeGreaterThan(one.Alex.pitch);
    const empty = pickVoices([], "en-US");
    expect(empty.Alex.voice).toBeUndefined();
    expect(empty.Sam.pitch).toBeGreaterThan(empty.Alex.pitch);
  });

  it("does not mistake a female voice for a male one", () => {
    const h = pickVoices([v("Google UK English Female", "en-GB"), v("Google UK English Male", "en-GB")], "en-GB");
    expect(h.Alex.voice?.name).toBe("Google UK English Male");
    expect(h.Sam.voice?.name).toBe("Google UK English Female");
  });
});
