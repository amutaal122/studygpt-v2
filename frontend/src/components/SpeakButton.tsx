"use client";

import { Square, Volume2 } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { plainText, speechChunks, speechLang } from "@/lib/speech";

const subscribe = () => () => {};
const supported = () => typeof window !== "undefined" && "speechSynthesis" in window;

/** Read markdown aloud with the browser's built-in voices (free, offline-capable, no server call). */
export function SpeakButton({ text, className, label = "Listen" }: { text: string; className?: string; label?: string }) {
  const ok = useSyncExternalStore(subscribe, supported, () => false);
  const [speaking, setSpeaking] = useState(false);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; if (supported()) window.speechSynthesis.cancel(); };
  }, []);

  if (!ok) return null;

  function toggle() {
    const synth = window.speechSynthesis;
    if (speaking) { synth.cancel(); setSpeaking(false); return; }
    synth.cancel(); // stop anything else that is playing
    const plain = plainText(text);
    const lang = speechLang(plain);
    const voice = lang ? synth.getVoices().find((v) => v.lang.toLowerCase().startsWith(lang.slice(0, 2))) : undefined;
    const parts = speechChunks(plain);
    if (!parts.length) return;
    parts.forEach((p, i) => {
      const u = new SpeechSynthesisUtterance(p);
      if (lang) u.lang = lang;
      if (voice) u.voice = voice;
      if (i === parts.length - 1) u.onend = () => alive.current && setSpeaking(false);
      u.onerror = () => alive.current && setSpeaking(false);
      synth.speak(u);
    });
    setSpeaking(true);
  }

  return (
    <button onClick={toggle} aria-label={speaking ? "Stop reading" : label} title={speaking ? "Stop reading" : label} aria-pressed={speaking}
      className={className ?? "rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-white"}>
      {speaking ? <Square className="size-4 fill-current" /> : <Volume2 className="size-4" />}
    </button>
  );
}
