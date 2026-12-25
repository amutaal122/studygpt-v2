// Text-to-speech helpers: turn markdown into plain spoken text and split it into utterance-sized pieces.

const CITE = /[[【〔［]\s*\d{1,2}(?:†[^\]】〕］\n]*)?\s*[\]】〕］]/g;

/** Markdown (with [n] citations) -> plain text suitable for reading aloud. */
export function plainText(md: string): string {
  return md
    .replace(/```[\s\S]*?(```|$)/g, " ") // code blocks are not read
    .replace(/`([^`]*)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ") // images
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1") // links -> their text
    .replace(CITE, "")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "") // headings
    .replace(/^\s*[-*+]\s+/gm, "") // bullets
    .replace(/^\s*\d+[.)]\s+/gm, "") // numbered lists
    .replace(/^\s*>\s?/gm, "") // quotes
    .replace(/^\s*\|?[\s:|-]+\|[\s:|-]*$/gm, "") // table separator rows
    .replace(/\|/g, ", ")
    .replace(/[*_~]{1,3}([^*_~]+)[*_~]{1,3}/g, "$1") // emphasis
    .replace(/^-{3,}$/gm, "")
    .replace(/[ \t]+/g, " ")
    .replace(/\n{2,}/g, "\n")
    .trim();
}

/** Split into pieces of at most `max` characters at sentence ends (browsers cut off very long utterances). */
export function speechChunks(text: string, max = 220): string[] {
  const sentences = text.match(/[^.!?؟۔\n]+[.!?؟۔]*\s*/g) ?? [];
  const out: string[] = [];
  let buf = "";
  for (let s of sentences) {
    s = s.trim();
    if (!s) continue;
    while (s.length > max) { // one very long sentence: split at a space
      const cut = s.lastIndexOf(" ", max) > 0 ? s.lastIndexOf(" ", max) : max;
      if (buf) { out.push(buf); buf = ""; }
      out.push(s.slice(0, cut).trim());
      s = s.slice(cut).trim();
    }
    if (buf && buf.length + s.length + 1 > max) { out.push(buf); buf = s; } else buf = buf ? `${buf} ${s}` : s;
  }
  if (buf) out.push(buf);
  return out.filter(Boolean);
}

/** A BCP-47 language for the text: Urdu or Arabic script, else the browser default. */
export function speechLang(text: string): string | undefined {
  const arabicScript = (text.match(/[\u0600-\u06FF]/g) ?? []).length;
  if (arabicScript < text.length * 0.2) return undefined;
  return /[ٹڈڑںےۓھ]/.test(text) ? "ur-PK" : "ar";
}
