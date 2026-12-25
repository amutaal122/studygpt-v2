"use client";

import { Check, KeyRound, Loader2, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useApp } from "@/components/AppContext";
import { YourData } from "@/components/YourData";
import { btnGhost, btnIcon, btnPrimary, card, ErrorBox, errorMessage, Page, Spinner } from "@/components/ui";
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
