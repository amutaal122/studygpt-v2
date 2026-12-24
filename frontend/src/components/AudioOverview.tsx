"use client";

import { Pause, Play, SkipBack, SkipForward } from "lucide-react";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { minutes, parseDialogue, pickVoices } from "@/lib/dialogue";
import { speechChunks, speechLang } from "@/lib/speech";
import type { Source } from "@/lib/api";
import { Markdown } from "./Markdown";
import { btnIcon } from "./ui";

const RATES = [0.75, 1, 1.25, 1.5];
const supported = () => typeof window !== "undefined" && "speechSynthesis" in window;
const noop = () => () => {};

// The voice list loads late in Chrome and comes back as a new array on every call: keep one copy until it changes.
let voiceCache: SpeechSynthesisVoice[] = [];
function getVoices() {
  const v = window.speechSynthesis.getVoices();
  if (v.length !== voiceCache.length || v.some((x, i) => x.voiceURI !== voiceCache[i].voiceURI)) voiceCache = v;
  return voiceCache;
}
function subscribeVoices(cb: () => void) {
  const s = window.speechSynthesis;
  s.addEventListener?.("voiceschanged", cb);
  return () => s.removeEventListener?.("voiceschanged", cb);
}
const none: SpeechSynthesisVoice[] = [];

const HOST_STYLE = { Alex: "bg-sky-500/15 text-sky-200", Sam: "bg-amber-500/15 text-amber-200" } as const;

/** Plays a two-host audio overview (transcript first, a "now playing" bar kept at the bottom of the screen) with the browser's own voices (free, no server call), line by line,
 *  highlighting the line being spoken. Any line can be played from; the transcript keeps its citations. */
export function AudioOverview({ content, sources }: { content: string; sources: Source[] }) {
  const turns = useMemo(() => parseDialogue(content), [content]);
  const ok = useSyncExternalStore(noop, supported, () => false);
  const voices = useSyncExternalStore(ok ? subscribeVoices : noop, ok ? getVoices : () => none, () => none);
  const lang = useMemo(() => speechLang(turns.map((t) => t.spoken).join(" ")), [turns]);
  const hosts = useMemo(
    () => pickVoices(voices, lang ?? (typeof navigator !== "undefined" ? navigator.language : "en-US")),
    [voices, lang],
  );
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  const lines = useRef<(HTMLLIElement | null)[]>([]);

  // Speak the current line; when it ends, move to the next. Changing line, speed or voice restarts the line.
  useEffect(() => {
    if (!playing || !ok) return;
    const synth = window.speechSynthesis;
    const turn = turns[at];
    let stopped = false;
    const next = () => {
      if (stopped) return;
      if (at + 1 < turns.length) setAt(at + 1);
      else { setPlaying(false); setAt(0); }
    };
    synth.cancel(); // anything else reading aloud stops
    const parts = turn ? speechChunks(turn.spoken) : [];
    if (!parts.length) { const t = setTimeout(next, 0); return () => { stopped = true; clearTimeout(t); }; }
    const host = hosts[turn.speaker];
    parts.forEach((p, i) => {
      const u = new SpeechSynthesisUtterance(p);
      if (lang) u.lang = lang;
      if (host.voice) u.voice = host.voice as SpeechSynthesisVoice;
      u.pitch = host.pitch;
      u.rate = rate;
      if (i === parts.length - 1) u.onend = next;
      u.onerror = (e) => {
        if (stopped || e.error === "interrupted" || e.error === "canceled") return;
        setPlaying(false);
      };
      synth.speak(u);
    });
    return () => { stopped = true; synth.cancel(); };
  }, [playing, at, rate, hosts, lang, ok, turns]);

  // Leaving the page pauses: coming back never starts talking by itself.
  useEffect(() => () => setPlaying(false), []);

  useEffect(() => {
    if (playing) lines.current[at]?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [at, playing]);

  if (!turns.length) return <Markdown text={content} sources={sources} />;

  const go = (i: number) => { setAt(Math.min(Math.max(i, 0), turns.length - 1)); setPlaying(true); };
  const done = playing || at > 0 ? Math.round((at / Math.max(turns.length - 1, 1)) * 100) : 0;

  return (
    <div>
      <ol className="space-y-3" aria-label="Transcript">
        {turns.map((t, i) => (
          <li key={i} ref={(el) => { lines.current[i] = el; }}
            className={`flex gap-3 rounded-2xl p-3 transition ${i === at && (playing || at > 0) ? "bg-white/[0.07] ring-1 ring-white/20" : ""}`}
            aria-current={i === at && playing ? "true" : undefined}>
            <button onClick={() => (ok ? go(i) : undefined)} disabled={!ok} aria-label={`Play from line ${i + 1} (${t.speaker})`}
              className={`h-fit shrink-0 rounded-full px-2.5 py-1 text-xs font-medium ${HOST_STYLE[t.speaker]} disabled:cursor-default pointer-coarse:min-h-11 pointer-coarse:px-3.5`}>
              {t.speaker}
            </button>
            <div className="min-w-0 flex-1"><Markdown text={t.text} sources={sources} /></div>
          </li>
        ))}
      </ol>
      <div className="sticky bottom-3 z-10 mt-6 rounded-2xl border border-line bg-surface p-3 shadow-lg sm:p-4 print:hidden" role="group" aria-label="Audio player">
        {ok ? (
          <>
            <div className="flex flex-wrap items-center gap-3">
              <button onClick={() => go(at - 1)} disabled={at === 0} aria-label="Previous line" className={`${btnIcon} disabled:opacity-40`}><SkipBack className="size-5" /></button>
              <button onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause" : at > 0 ? "Resume" : "Play"}
                className="inline-flex size-12 items-center justify-center rounded-full bg-white text-black transition hover:bg-white/90">
                {playing ? <Pause className="size-5 fill-current" /> : <Play className="size-5 translate-x-px fill-current" />}
              </button>
              <button onClick={() => go(at + 1)} disabled={at >= turns.length - 1} aria-label="Next line" className={`${btnIcon} disabled:opacity-40`}><SkipForward className="size-5" /></button>
              <div className="order-last min-w-0 basis-full text-sm sm:order-none sm:basis-0 sm:flex-1">
                <p aria-live="polite">{playing ? `${turns[at].speaker} is speaking` : at > 0 ? "Paused" : "Ready to play"}</p>
                <p className="text-xs text-muted">Line {at + 1} of {turns.length} · about {minutes(turns, rate)} min</p>
              </div>
              <label className="ml-auto flex items-center gap-2 text-sm text-muted sm:ml-0">
                Speed
                <select value={rate} onChange={(e) => setRate(Number(e.target.value))}
                  className="rounded-lg border border-line bg-surface px-2 py-1.5 text-sm text-white outline-none pointer-coarse:min-h-11">
                  {RATES.map((r) => <option key={r} value={r}>{r}×</option>)}
                </select>
              </label>
            </div>
            <div className="mt-3 h-1 overflow-hidden rounded-full bg-white/10" role="progressbar" aria-label="Progress" aria-valuenow={done} aria-valuemin={0} aria-valuemax={100}>
              <div className="h-full bg-white/70 transition-[width]" style={{ width: `${done}%` }} />
            </div>
            <p className="mt-2 hidden text-xs text-muted sm:block">Uses your device&apos;s voices, so it works free and the sound depends on your device. Tap a name to play from that line.</p>
          </>
        ) : (
          <p className="text-sm text-muted">This browser cannot read aloud. The full conversation is below.</p>
        )}
      </div>

    </div>
  );
}
