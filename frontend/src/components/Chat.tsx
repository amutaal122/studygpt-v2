"use client";

import { ArrowUp, BookmarkPlus, Check, Copy, FileText, Loader2, Mic, MicOff, Paperclip, Plus, ShieldCheck, Square, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "./AppContext";
import { Markdown } from "./Markdown";
import { SpeakButton } from "./SpeakButton";
import { TodayPanel } from "./TodayPanel";
import { btnIcon } from "./ui";
import { noteFromAnswer } from "@/lib/saveNote";
import { api, ApiError, createHighlight, type Rating, type Note, streamChat, streamGuide, type Level, type Source, type StoredMessage, type Verification } from "@/lib/api";
import { AnswerRating } from "./AnswerRating";
import { matchCommands, MODE_LABEL, slashQuery, type AnswerMode, type SlashCommand } from "@/lib/slash";
import { isPending, useDocuments } from "@/lib/useDocuments";

type Msg = {
  id: string;
  serverId?: string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  suggestions?: string[];
  progress?: string;
  streaming?: boolean;
  warning?: string;
  verification?: Verification;
  error?: string;
  upgrade?: boolean;
  feedback?: Rating | null;
};

const LEVELS: { value: Level | ""; label: string }[] = [
  { value: "", label: "Level: auto" },
  { value: "school", label: "School" },
  { value: "university", label: "University" },
  { value: "competitive", label: "Competitive exam" },
];

/** Only read in the browser: the chat renders after sign-in, never on the server. */
function readUseLibrary(): boolean {
  try { return localStorage.getItem("studygpt.useLibrary") === "1"; } catch { return false; }
}

let counter = 0;
const uid = () => `m${Date.now()}-${counter++}`;

export function Chat({ conversationId, onStarted }: { conversationId?: string; onStarted?: () => void }) {
  const { refreshConversations, refreshUsage, level, setLevel } = useApp();
  const { docs, listed, uploading, error: docError, clearError, upload } = useDocuments();
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(Boolean(conversationId));
  const router = useRouter();
  const [menu, setMenu] = useState(false);
  const [mode, setMode] = useState<AnswerMode>("tutor");
  const [slashIdx, setSlashIdx] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [listening, setListening] = useState(false);
  // A document deleted elsewhere must not stay selected.
  if (listed && selected.some((id) => !docs.some((d) => d.id === id))) setSelected(selected.filter((id) => docs.some((d) => d.id === id)));
  const [useLibrary, setUseLibrary] = useState(readUseLibrary);
  const toggleLibrary = (on: boolean) => { setUseLibrary(on); try { localStorage.setItem("studygpt.useLibrary", on ? "1" : "0"); } catch {} };
  const convRef = useRef<string | null>(conversationId ?? null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const recRef = useRef<SpeechRecognition | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  // Load an existing conversation.
  useEffect(() => {
    if (!conversationId) return;
    let alive = true;
    api<StoredMessage[]>(`/conversations/${conversationId}/messages`)
      .then((rows) => {
        if (!alive || abortRef.current) return; // never overwrite an answer that is still arriving
        setMessages(rows.map((m) => ({ id: m.id, serverId: m.id, role: m.role, content: m.content, sources: m.citations ?? [], suggestions: m.suggestions ?? undefined, verification: m.verification ?? undefined, feedback: m.feedback })));
      })
      .catch((e) => {
        if (alive) setMessages([{ id: uid(), role: "assistant", content: "", sources: [], error: e instanceof ApiError ? e.message : "Could not load this chat." }]);
      })
      .finally(() => alive && setLoadingHistory(false));
    return () => { alive = false; };
  }, [conversationId]);

  // This cleanup also runs when Next only hides the page, and the answer must carry on then.
  // Only a chat that has really been removed from the page stops its request.
  useEffect(() => {
    const root = rootRef.current;
    return () => {
      recRef.current?.abort();
      if (!root?.isConnected) abortRef.current?.abort();
    };
  }, []);

  const toggleMic = useCallback(() => {
    if (listening) {
      recRef.current?.stop();
      return;
    }
    const SR = window.SpeechRecognition ?? window.webkitSpeechRecognition;
    if (!SR) return;
    const rec = new SR();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = ""; // browser default = user's language
    let final = "";
    rec.onresult = (e: SpeechRecognitionEvent) => {
      let interim = "";
      for (let i = 0; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) final += t;
        else interim += t;
      }
      setInput((prev) => {
        const base = prev.trimEnd();
        const space = base ? " " : "";
        return final ? base + space + final.trim() + (interim ? " " + interim : "") : base + space + interim;
      });
    };
    rec.onend = () => { setListening(false); recRef.current = null; };
    rec.onerror = () => { setListening(false); recRef.current = null; };
    recRef.current = rec;
    rec.start();
    setListening(true);
  }, [listening]);

  // Only a new message moves the page. While an answer streams in, the student scrolls at their own pace.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages.length]);

  useEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 200)}px`;
  }, [input]);

  const patchLast = (fn: (m: Msg) => Msg) =>
    setMessages((ms) => ms.map((m, i) => (i === ms.length - 1 ? fn(m) : m)));

  // Follow-up questions are a nice-to-have: any failure is ignored.
  const loadSuggestions = useCallback((conversation: string, messageId: string) => {
    api<{ questions: string[] }>(`/conversations/${conversation}/messages/${messageId}/suggestions`, { method: "POST" })
      .then((r) => {
        if (r.questions.length) setMessages((ms) => ms.map((m) => (m.serverId === messageId ? { ...m, suggestions: r.questions } : m)));
      })
      .catch(() => {});
  }, []);

  const send = useCallback(async (text: string) => {
    text = text.trim();
    if (!text || busy) return;
    setInput("");
    setBusy(true);
    setMessages((ms) => [...ms, { id: uid(), role: "user", content: text, sources: [] },
      { id: uid(), role: "assistant", content: "", sources: [], streaming: true }]);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    let doneId: string | null = null;
    try {
      for await (const ev of streamChat(
        { message: text, conversation_id: convRef.current, document_ids: selected.length ? selected : null, level, mode, use_library: useLibrary },
        ctrl.signal,
      )) {
        if (ev.event === "meta") {
          if (!convRef.current) {
            convRef.current = ev.data.conversation_id;
            onStarted?.();
            // Not if the student has already moved to another page: that would rewrite its address.
            if (window.location.pathname === "/") window.history.replaceState(null, "", `/c/${ev.data.conversation_id}`); // no remount: keeps the stream
          }
        } else if (ev.event === "token") {
          patchLast((m) => ({ ...m, content: m.content + ev.data.text }));
        } else if (ev.event === "checking") {
          patchLast((m) => ({ ...m, serverId: ev.data.message_id, sources: ev.data.citations, progress: "Checking this against your sources" }));
        } else if (ev.event === "done") {
          doneId = ev.data.message_id;
          patchLast((m) => ({ ...m, streaming: false, content: ev.data.content ?? m.content, verification: ev.data.verification, serverId: ev.data.message_id, sources: ev.data.citations,
            warning: ev.data.warning === "uncited" ? "This answer doesn't cite your documents, so it may be general knowledge. Treat it with caution."
              : ev.data.warning === "general" ? "This answer is general knowledge, not from your documents." : undefined }));
        } else if (ev.event === "error") {
          patchLast((m) => ({ ...m, streaming: false, error: ev.data.message }));
        }
      }
    } catch (e) {
      const aborted = (e as Error).name === "AbortError";
      patchLast((m) => ({ ...m, streaming: false,
        error: aborted ? undefined : e instanceof ApiError ? e.message : "Something went wrong. Please try again.",
        upgrade: e instanceof ApiError && e.upgrade }));
    } finally {
      patchLast((m) => (m.streaming ? { ...m, streaming: false } : m));
      if (doneId && convRef.current) loadSuggestions(convRef.current, doneId); // best effort, never blocks the chat
      setBusy(false);
      abortRef.current = null;
      refreshConversations();
      refreshUsage();
    }
  }, [busy, selected, level, mode, useLibrary, refreshConversations, refreshUsage, loadSuggestions, onStarted]);

  // /guide: a staged study guide. Each finished stage is appended as it arrives.
  const runGuide = useCallback(async () => {
    if (busy) return;
    const names = selected.length ? docs.filter((d) => selected.includes(d.id)).map((d) => d.filename) : [];
    setBusy(true);
    setMessages((ms) => [...ms,
      { id: uid(), role: "user", content: `/guide ${names.length ? names.join(", ") : "(all my documents)"}`, sources: [] },
      { id: uid(), role: "assistant", content: "", sources: [], streaming: true, progress: "Starting…" }]);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      for await (const ev of streamGuide({ document_ids: selected.length ? selected : null, level }, ctrl.signal)) {
        if (ev.event === "stage") {
          patchLast((m) => ({ ...m, progress: `Stage ${ev.data.n} of 5: ${ev.data.title}…` }));
        } else if (ev.event === "section") {
          patchLast((m) => ({ ...m, content: m.content ? `${m.content}\n\n${ev.data.markdown}` : ev.data.markdown }));
        } else if (ev.event === "done") {
          patchLast((m) => ({ ...m, streaming: false, progress: undefined, content: ev.data.content ?? m.content, sources: ev.data.sources }));
        } else if (ev.event === "error") {
          patchLast((m) => ({ ...m, streaming: false, progress: undefined, error: ev.data.message }));
        }
      }
    } catch (e) {
      const aborted = (e as Error).name === "AbortError";
      patchLast((m) => ({ ...m, streaming: false, progress: undefined,
        error: aborted ? undefined : e instanceof ApiError ? e.message : "Something went wrong. Please try again.",
        upgrade: e instanceof ApiError && e.upgrade }));
    } finally {
      patchLast((m) => (m.streaming ? { ...m, streaming: false, progress: undefined } : m));
      setBusy(false);
      abortRef.current = null;
      refreshUsage();
    }
  }, [busy, selected, docs, level, refreshUsage]);

  const matches = matchCommands(slashQuery(input));
  const slashOpen = matches.length > 0;
  const active = Math.min(slashIdx, Math.max(matches.length - 1, 0));

  const runCommand = (c: SlashCommand) => {
    setInput("");
    setSlashIdx(0);
    if (c.kind === "mode") setMode(c.mode);
    else if (c.kind === "level") void setLevel(c.level);
    else if (c.kind === "guide") void runGuide();
    else router.push(c.href);
  };

  const empty = messages.length === 0 && !loadingHistory;

  const composer = (
    <div className="mx-auto w-full max-w-3xl px-4">
      <div className="relative">
        {slashOpen && (
          <ul id="slash-menu" role="listbox" aria-label="Commands"
            className="absolute bottom-full left-0 z-10 mb-2 max-h-72 w-full max-w-sm overflow-y-auto rounded-2xl border border-line bg-surface p-1.5 shadow-xl">
            {matches.map((c, i) => (
              <li key={c.name} id={`slash-${c.name}`} role="option" aria-selected={i === active}
                onMouseDown={(e) => { e.preventDefault(); runCommand(c); }} onMouseEnter={() => setSlashIdx(i)}
                className={`flex cursor-pointer items-baseline gap-3 rounded-lg px-3 py-2 text-sm ${i === active ? "bg-white/10" : ""}`}>
                <span className="font-medium">/{c.name}</span>
                <span className="truncate text-muted">{c.hint}</span>
                <span className="ml-auto shrink-0 text-xs text-muted">{c.group}</span>
              </li>
            ))}
          </ul>
        )}
        {mode !== "tutor" && (
          <div className="mb-2 flex">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1 text-xs">
              Mode: {MODE_LABEL[mode]}
              <button onClick={() => setMode("tutor")} aria-label="Clear answer mode" className="rounded-full p-0.5 hover:bg-white/10 pointer-coarse:-m-3.5 pointer-coarse:p-4"><X className="size-3" /></button>
            </span>
          </div>
        )}
        {menu && (
          <div className="absolute bottom-full left-0 z-10 mb-2 w-80 rounded-2xl border border-line bg-surface p-2 shadow-xl">
            <button onClick={() => { fileRef.current?.click(); setMenu(false); }}
              className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-white/10">
              <Paperclip className="size-4" /> Upload a file (PDF, DOCX, PPTX, TXT)
            </button>
            <p className="px-3 pb-1 pt-2 text-xs uppercase tracking-wide text-muted">Answer from</p>
            <label className="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm hover:bg-white/10">
              <input type="radio" name="scope" checked={selected.length === 0} onChange={() => setSelected([])} /> All my documents
            </label>
            <div className="max-h-48 overflow-y-auto">
              {docs.map((d) => (
                <label key={d.id} className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm ${d.status === "ready" ? "cursor-pointer hover:bg-white/10" : "opacity-50"}`}>
                  <input type="checkbox" disabled={d.status !== "ready"} checked={selected.includes(d.id)}
                    onChange={(e) => setSelected((s) => (e.target.checked ? [...s, d.id] : s.filter((x) => x !== d.id)))} />
                  <span className="truncate">{d.filename}</span>
                  {isPending(d) && <Loader2 className="ml-auto size-3 animate-spin" />}
                  {d.status === "failed" && <span className="ml-auto text-xs text-red-300">failed</span>}
                </label>
              ))}
            </div>
          </div>
        )}
        <div className="flex items-end gap-2 rounded-3xl bg-surface px-3 py-2.5">
          <button onClick={() => setMenu((v) => !v)} aria-label="Attach or choose documents" aria-expanded={menu}
            className="mb-0.5 rounded-full p-2 text-white hover:bg-white/10 pointer-coarse:p-3">
            {uploading ? <Loader2 className="size-5 animate-spin" /> : <Plus className="size-5" />}
          </button>
          <textarea
            ref={taRef}
            rows={1}
            dir="auto"
            value={input}
            onChange={(e) => { setInput(e.target.value); setSlashIdx(0); }}
            onKeyDown={(e) => {
              if (slashOpen && !e.nativeEvent.isComposing) {
                if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                  e.preventDefault();
                  setSlashIdx((active + (e.key === "ArrowDown" ? 1 : matches.length - 1)) % matches.length);
                  return;
                }
                if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); runCommand(matches[active]); return; }
                if (e.key === "Escape") { e.preventDefault(); setInput(""); return; }
              }
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                send(input);
              }
            }}
            placeholder="Ask StudyGPT, or type / for commands"
            aria-label="Message"
            role="combobox"
            aria-expanded={slashOpen}
            aria-controls="slash-menu"
            aria-activedescendant={slashOpen ? `slash-${matches[active].name}` : undefined}
            maxLength={4000}
            className="max-h-52 min-h-10 flex-1 resize-none bg-transparent py-2 text-[16px] leading-6 outline-none placeholder:text-muted"
          />
          {typeof window !== "undefined" && (window.SpeechRecognition ?? window.webkitSpeechRecognition) && (
            <button onClick={toggleMic} aria-label={listening ? "Stop listening" : "Voice input"}
              className={`mb-0.5 rounded-full p-2 transition pointer-coarse:p-3.5 ${listening ? "bg-red-500 text-white animate-pulse" : "text-white hover:bg-white/10"}`}>
              {listening ? <MicOff className="size-4" /> : <Mic className="size-4" />}
            </button>
          )}
          {busy ? (
            <button onClick={() => abortRef.current?.abort()} aria-label="Stop generating"
              className="mb-0.5 rounded-full bg-white p-2.5 text-black pointer-coarse:p-3.5"><Square className="size-4 fill-current" /></button>
          ) : (
            <button onClick={() => send(input)} disabled={!input.trim()} aria-label="Send message"
              className="mb-0.5 rounded-full bg-white p-2.5 text-black transition disabled:bg-white/20 disabled:text-white/40 pointer-coarse:p-3.5">
              <ArrowUp className="size-4" />
            </button>
          )}
        </div>
      </div>
      {(selected.length > 0 || docError) && (
        <p className="mt-2 px-2 text-xs text-muted">
          {selected.length > 0 && <>Answering from {selected.length} selected document{selected.length > 1 ? "s" : ""}. </>}
          {docError && <button onClick={clearError} className="text-red-300">{docError}</button>}
        </p>
      )}
      <label className="mt-2 flex cursor-pointer items-center justify-center gap-2 text-xs text-muted pointer-coarse:min-h-11">
        <input type="checkbox" checked={useLibrary} onChange={(e) => toggleLibrary(e.target.checked)} />
        Include library (open-licensed reference articles)
      </label>
      <p className="py-3 text-center text-xs text-muted">StudyGPT can make mistakes. Check the cited sources for anything important.</p>
      <input ref={fileRef} type="file" hidden accept=".pdf,.doc,.docx,.ppt,.pptx,.txt"
        onChange={async (e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) await upload(f); }} />
    </div>
  );

  return (
    <div ref={rootRef} className="flex h-full flex-col">
      <header className="flex justify-end px-4 py-3">
        <select aria-label="Study level" value={level ?? ""} onChange={(e) => setLevel((e.target.value || null) as Level | null)}
          className="rounded-full border border-line bg-black px-3 py-1.5 text-sm outline-none hover:bg-white/10">
          {LEVELS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
        </select>
      </header>

      {empty ? (
        <div className="flex flex-1 flex-col items-center justify-center pb-24">
          <h1 className="mb-8 px-4 text-center text-3xl font-medium">Where should we begin?</h1>
          <div className="w-full">{composer}</div>
          <div className="mt-2 flex flex-wrap justify-center gap-2 px-4">
            {["What can you do?", "Summarize my notes", "Quiz me on my notes"].map((q) => (
              <button key={q} onClick={() => send(q)} className="rounded-full border border-line px-4 py-2 text-sm hover:bg-white/10 pointer-coarse:min-h-11">{q}</button>
            ))}
          </div>
          <TodayPanel />
        </div>
      ) : (
        <>
          <div className="flex-1 overflow-y-auto" aria-live="polite">
            <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-4">
              {loadingHistory && <Loader2 className="mx-auto size-5 animate-spin text-muted" />}
              {messages.map((m, i) => <Bubble key={m.id} m={m} question={messages[i - 1]?.role === "user" ? messages[i - 1].content : undefined} onPick={i === messages.length - 1 && !busy ? send : undefined} />)}
              <div ref={bottomRef} />
            </div>
          </div>
          {composer}
        </>
      )}
    </div>
  );
}

function Bubble({ m, question, onPick }: { m: Msg; question?: string; onPick?: (q: string) => void }) {
  if (m.role === "user") {
    return (
      <div className="flex justify-end">
        <div dir="auto" className="max-w-[85%] whitespace-pre-wrap rounded-3xl bg-surface-2 px-5 py-2.5">{m.content}</div>
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <div className={m.streaming ? "caret" : ""}>
        {m.content ? <Markdown text={m.content} sources={m.sources} /> : m.streaming && !m.progress ? <span className="animate-pulse text-muted">Thinking</span> : null}
        {m.streaming && m.progress && <p role="status" className="mt-3 flex items-center gap-2 text-sm text-muted"><Loader2 className="size-4 animate-spin" />{m.progress}</p>}
      </div>
      {!m.streaming && m.content && !m.error && <AnswerActions text={m.content} question={question} sources={m.sources} serverId={m.serverId} feedback={m.feedback} />}
      {m.sources.length > 0 && (
        <ul className="flex flex-wrap gap-2 pt-1" aria-label="Sources">
          {m.sources.map((s) => (
            <li key={s.n}>
              <details className="group rounded-xl border border-line bg-surface/60 text-xs">
                <summary className="flex cursor-pointer list-none items-center gap-1.5 px-2.5 py-1.5 hover:bg-white/10 rounded-xl">
                  <FileText className="size-3.5 text-muted" />
                  <span className="font-medium">[{s.n}]</span>
                  <span className="max-w-48 truncate">{s.filename}{s.page ? ` · p.${s.page}` : ""}</span>
                </summary>
                {s.snippet && <p dir="auto" className="max-w-sm border-t border-line px-3 py-2 text-muted">{s.snippet}…</p>}
                {!s.library && s.document_id && s.snippet && <SaveHighlight source={s} />}
                {s.library && s.url && (
                  <p className="border-t border-line px-3 py-2 text-muted">
                    <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-white underline">Open the source</a> · Library · {s.license}
                  </p>
                )}
              </details>
            </li>
          ))}
        </ul>
      )}
      {!m.streaming && m.verification && <Checked v={m.verification} />}
      {m.warning && <p className="text-sm text-amber-300">{m.warning}</p>}
      {onPick && m.suggestions && m.suggestions.length > 0 && (
        <ul className="flex flex-col items-start gap-2 pt-2" aria-label="Suggested follow-up questions">
          {m.suggestions.map((q) => (
            <li key={q}>
              <button onClick={() => onPick(q)} dir="auto"
                className="rounded-2xl border border-line px-4 py-2 text-left text-sm hover:bg-white/10 pointer-coarse:min-h-11">{q}</button>
            </li>
          ))}
        </ul>
      )}
      {m.error && (
        <p role="alert" className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-200">
          {m.error}{m.upgrade && " Upgrade options are coming soon."}
        </p>
      )}
    </div>
  );
}

function SaveHighlight({ source }: { source: Source }) {
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  async function save() {
    setState("saving");
    try {
      await createHighlight({ document_id: source.document_id, text: source.snippet!, page_or_chunk: source.page });
      setState("saved");
    } catch {
      setState("error");
    }
  }
  return (
    <div className="border-t border-line px-3 py-2">
      <button onClick={save} disabled={state === "saving" || state === "saved"} className="text-muted underline hover:text-white disabled:no-underline pointer-coarse:min-h-11">
        {state === "saved" ? "Saved to highlights" : state === "saving" ? "Saving…" : "Save highlight"}
      </button>
      {state === "error" && <span role="alert" className="ml-2 text-red-300">Could not save. Try again.</span>}
    </div>
  );
}

function Checked({ v }: { v: Verification }) {
  if (v.status === "supported") {
    return <p className="flex items-center gap-1.5 text-xs text-muted"><ShieldCheck className="size-3.5 text-emerald-400" /> Checked against the cited sources{v.revised ? ", with one correction" : ""}</p>;
  }
  if (v.status !== "flagged") return null; // the check could not run: claim nothing
  return (
    <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
      <p>The cited sources do not clearly support these parts, so check them yourself:</p>
      <ul className="mt-1 list-disc pl-5">{v.unsupported.map((c) => <li key={c} dir="auto">{c}</li>)}</ul>
    </div>
  );
}

function AnswerActions({ text, question, sources, serverId, feedback }: { text: string; question?: string; sources: Source[]; serverId?: string; feedback?: Rating | null }) {
  const [copied, setCopied] = useState(false);
  const [note, setNote] = useState<{ state: "idle" | "saving" | "saved" | "error"; id?: string }>({ state: "idle" });
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {}
  }
  async function save() {
    if (note.state === "saving" || note.state === "saved") return;
    setNote({ state: "saving" });
    try {
      const n = await api<Note>("/notes", { method: "POST", body: JSON.stringify(noteFromAnswer(question, text, sources)) });
      setNote({ state: "saved", id: n.id });
    } catch {
      setNote({ state: "error" });
    }
  }
  const label = note.state === "saved" ? "Saved to notes" : "Save to notes";
  return (
    <div className="flex flex-wrap items-center gap-1 print:hidden">
      <button onClick={copy} aria-label={copied ? "Copied" : "Copy answer"} title="Copy answer" className={btnIcon}>
        {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
      </button>
      <SpeakButton text={text} label="Read answer aloud" />
      {serverId && <AnswerRating serverId={serverId} feedback={feedback} />}
      <button onClick={save} disabled={note.state === "saving"} aria-label={label} title={label} className={btnIcon}>
        {note.state === "saving" ? <Loader2 className="size-4 animate-spin" /> : note.state === "saved" ? <Check className="size-4" /> : <BookmarkPlus className="size-4" />}
      </button>
      {note.state === "saved" && <Link href={`/notes/${note.id}`} className="px-1 text-xs text-muted underline hover:text-white pointer-coarse:flex pointer-coarse:min-h-11 pointer-coarse:items-center">Open note</Link>}
      {note.state === "error" && <span role="alert" className="px-1 text-xs text-red-300">Could not save. Try again.</span>}
    </div>
  );
}
