"use client";

import { Check, Download, KeyRound, Loader2, ShieldAlert, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useApp } from "@/components/AppContext";
import { btnGhost, btnIcon, btnPrimary, card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
import { downloadText } from "@/lib/download";
import { api, type KeyProvider, type KeysOut, type StoredKey } from "@/lib/api";

const PROVIDERS: { id: KeyProvider; name: string; where: string; url: string }[] = [
  { id: "groq", name: "Groq", where: "console.groq.com/keys", url: "https://console.groq.com/keys" },
  { id: "gemini", name: "Google Gemini", where: "aistudio.google.com/apikey", url: "https://aistudio.google.com/apikey" },
  { id: "openrouter", name: "OpenRouter", where: "openrouter.ai/settings/keys", url: "https://openrouter.ai/settings/keys" },
];

const input = "w-full rounded-xl border border-line bg-transparent px-3 py-2 text-sm outline-none focus:border-white/40";

function ProviderRow({ p, stored, onChange }: { p: (typeof PROVIDERS)[number]; stored?: StoredKey; onChange: () => void }) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(`/me/keys/${p.id}`, { method: "PUT", body: JSON.stringify({ api_key: value }) });
      setValue("");
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
      onChange();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!window.confirm(`Remove your ${p.name} key?`)) return;
    setError(null);
    try {
      await api(`/me/keys/${p.id}`, { method: "DELETE" });
      onChange();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <li className="py-4">
      <div className="mb-2 flex items-center justify-between gap-3">
        <span className="font-medium">{p.name}</span>
        {stored && (
          <span className="flex items-center gap-2 text-xs text-muted">
            {stored.usable ? <>Saved: ••••{stored.hint}</> : <span className="text-amber-300">Saved key can no longer be read. Enter it again.</span>}
            <button onClick={remove} aria-label={`Remove ${p.name} key`} className={btnIcon}><Trash2 className="size-4" /></button>
          </span>
        )}
      </div>
      <form onSubmit={save} className="flex gap-2">
        <input type="password" autoComplete="off" spellCheck={false} className={input} value={value}
          aria-label={`${p.name} API key`} placeholder={stored ? "Paste a new key to replace it" : "Paste your API key"}
          onChange={(e) => setValue(e.target.value)} />
        <button disabled={busy || value.trim().length < 10} className={stored ? btnGhost : btnPrimary}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : saved ? <Check className="size-4" /> : null}
          {busy ? "Checking…" : saved ? "Saved" : "Save"}
        </button>
      </form>
      <p className="mt-1.5 text-xs text-muted">Get a free key at <a href={p.url} target="_blank" rel="noreferrer" className="underline hover:text-white">{p.where}</a>.</p>
      {error && <p role="alert" className="mt-2 text-sm text-red-300">{error}</p>}
    </li>
  );
}

const CONFIRM_WORD = "DELETE";

/** Download everything as a file, or delete everything. Deleting needs the word typed, so it cannot happen by a stray tap. */
function YourData() {
  const [busy, setBusy] = useState<"export" | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const [open, setOpen] = useState(false);

  async function download() {
    setBusy("export");
    setError(null);
    try {
      const data = await api<unknown>("/me/export");
      downloadText("studygpt-data.json", JSON.stringify(data, null, 2), "application/json");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  async function wipe(e: React.FormEvent) {
    e.preventDefault();
    setBusy("delete");
    setError(null);
    try {
      await api("/me/delete-data", { method: "POST", body: JSON.stringify({ confirm: CONFIRM_WORD }) });
      window.location.reload(); // reload: nothing from the deleted data stays on screen
    } catch (err) {
      setError(errorMessage(err));
      setBusy(null);
    }
  }

  return (
    <section className={`${card} mt-6`}>
      <h2 className="mb-1 flex items-center gap-2 font-medium"><ShieldAlert className="size-4" /> Your data</h2>
      <p className="text-sm text-muted">
        Download everything you made (chats, notes, summaries, quizzes, flashcards, plans) as one file. Uploaded files are not
        included, so keep your originals. Your own API keys are never exported.
      </p>
      {error && <div className="mt-3"><ErrorBox>{error}</ErrorBox></div>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button onClick={download} disabled={busy !== null} className={btnGhost}>
          {busy === "export" ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />} Download my data
        </button>
        {!open && <button onClick={() => setOpen(true)} className={`${btnGhost} text-red-300`}><Trash2 className="size-4" /> Delete all my data</button>}
      </div>
      {open && (
        <form onSubmit={wipe} className="mt-4 space-y-3 rounded-xl border border-red-500/40 bg-red-500/10 p-4">
          <p className="text-sm text-red-200">
            This permanently deletes your documents, chats, notes, summaries, quizzes, flashcards, study plans, share links and
            saved API keys. It cannot be undone. Your sign-in, plan and usage meter stay.
          </p>
          <label className="block text-sm">
            <span className="mb-1 block text-muted">Type {CONFIRM_WORD} to confirm</span>
            <input value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" autoCapitalize="characters" className={input} />
          </label>
          <div className="flex flex-wrap gap-2">
            <button disabled={typed !== CONFIRM_WORD || busy !== null} className="inline-flex items-center justify-center gap-2 rounded-full bg-red-500 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-red-400 disabled:opacity-40 pointer-coarse:min-h-11">
              {busy === "delete" ? <Loader2 className="size-4 animate-spin" /> : <Trash2 className="size-4" />} Delete everything
            </button>
            <button type="button" onClick={() => { setOpen(false); setTyped(""); setError(null); }} className={btnGhost}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  );
}

export default function SettingsPage() {
  const { refreshUsage } = useApp();
  const [data, setData] = useState<KeysOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => api<KeysOut>("/me/keys").then(setData).catch((e) => setError(errorMessage(e)));
  useEffect(() => {
    let alive = true;
    api<KeysOut>("/me/keys").then((r) => alive && setData(r)).catch((e) => alive && setError(errorMessage(e)));
    return () => { alive = false; };
  }, []);

  const changed = () => { void load(); refreshUsage(); };

  return (
    <Page title="Settings">
      {error && <ErrorBox>{error}</ErrorBox>}
      <section className={card}>
        <h2 className="mb-1 flex items-center gap-2 font-medium"><KeyRound className="size-4" /> Your own API keys</h2>
        <p className="text-sm text-muted">
          Add a free key from any of these providers and your AI requests run on your own quota instead of the shared one,
          with no monthly or daily limit from your plan. Keys are checked with the provider, stored encrypted and never shown again.
        </p>
        {data === null ? <Spinner /> : !data.enabled ? (
          <p className="mt-4 text-sm text-muted">Using your own key is not enabled on this server yet.</p>
        ) : (
          <ul className="mt-2 divide-y divide-line">
            {PROVIDERS.map((p) => <ProviderRow key={p.id} p={p} stored={data.keys.find((k) => k.provider === p.id)} onChange={changed} />)}
          </ul>
        )}
      </section>
      <YourData />
    </Page>
  );
}
