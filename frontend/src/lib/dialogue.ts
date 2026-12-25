// Audio overviews: a two-host script ("**Alex:** ..." paragraphs) played with the browser's built-in voices.
import { plainText } from "./speech";

export type Host = "Alex" | "Sam";
export type Turn = { speaker: Host; text: string; spoken: string };
type Voice = Pick<SpeechSynthesisVoice, "name" | "lang" | "default" | "voiceURI">;

const LABEL = /^\*\*(Alex|Sam):\*\*\s*/;
const WORDS_PER_MINUTE = 155;

/** The saved script -> turns. A paragraph without a speaker belongs to the turn before it. */
export function parseDialogue(content: string): Turn[] {
  const turns: { speaker: Host; text: string }[] = [];
  for (const para of content.split(/\n\s*\n/)) {
    const p = para.trim();
    if (!p) continue;
    const m = LABEL.exec(p);
    if (m) turns.push({ speaker: m[1] as Host, text: p.slice(m[0].length) });
    else if (turns.length) turns[turns.length - 1].text += `\n\n${p}`;
  }
  return turns.map((t) => ({ ...t, spoken: plainText(t.text) })).filter((t) => t.spoken);
}

/** Rough listening time in whole minutes (at least 1). */
export function minutes(turns: Turn[], rate = 1): number {
  const words = turns.reduce((n, t) => n + t.spoken.split(/\s+/).filter(Boolean).length, 0);
  return Math.max(1, Math.round(words / (WORDS_PER_MINUTE * rate)));
}

// Common voice names on Windows, macOS/iOS, Android and Chrome, used only to give the hosts different-sounding voices.
const FEMALE = /female|woman|zira|aria|jenny|sonia|libby|hazel|susan|samantha|karen|moira|tessa|victoria|fiona|serena|allison|ava|natasha|heera|kalpana|salma|zariyah|uzma|neerja/i;
const MALE = /\bmale\b|\bman\b|david|mark|guy|ryan|george|daniel|thomas|fred|oliver|arthur|aaron|ravi|hemant|asad|hamed|prabhat|william|christopher|eric/i;
const female = (v: Voice) => FEMALE.test(v.name);
const male = (v: Voice) => !female(v) && MALE.test(v.name);

export type HostVoice = { voice?: Voice; pitch: number };

/** Two voices for the language: different people when the device has them, else one voice at two pitches. */
export function pickVoices(voices: Voice[], lang: string): Record<Host, HostVoice> {
  const prefix = lang.slice(0, 2).toLowerCase();
  const exact = lang.toLowerCase();
  const fit = voices
    .filter((v) => v.lang.toLowerCase().replace("_", "-").startsWith(prefix))
    .sort((a, b) => Number(b.lang.toLowerCase().replace("_", "-") === exact) - Number(a.lang.toLowerCase().replace("_", "-") === exact)
      || Number(b.default) - Number(a.default));
  const alex = fit.find(male) ?? fit[0];
  const sam = fit.find((v) => v !== alex && female(v)) ?? fit.find((v) => v !== alex && !male(v)) ?? fit.find((v) => v !== alex);
  if (!sam) return { Alex: { voice: alex, pitch: 0.9 }, Sam: { voice: alex, pitch: 1.25 } };
  return { Alex: { voice: alex, pitch: 1 }, Sam: { voice: sam, pitch: 1 } };
}
