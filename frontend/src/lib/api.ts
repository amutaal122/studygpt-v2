import { supabase } from "./supabase";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Level = "school" | "university" | "competitive";
export type Source = {
  n: number;
  document_id: string;
  filename: string;
  page: number | null;
  heading: string | null;
  snippet?: string;
};
export type Conversation = { id: string; title: string; updated_at: string };
export type Doc = {
  id: string;
  filename: string;
  extension: string;
  size_bytes: number;
  status: string;
  error: string | null;
  created_at: string;
};
export type Usage = {
  plan: string;
  tokens_used: number;
  tokens_cap: number;
  requests_today: number;
  requests_cap: number;
  max_file_mb: number;
  max_documents: number;
  features: string[];
};
export type StoredMessage = { id: string; role: "user" | "assistant"; content: string; kind: string; citations: Source[] };

/** An API error with a message that is safe to show the student. */
export class ApiError extends Error {
  constructor(public status: number, message: string, public upgrade = false) {
    super(message);
  }
}

async function authHeader(): Promise<Record<string, string>> {
  const { data } = await supabase.auth.getSession();
  return data.session ? { Authorization: `Bearer ${data.session.access_token}` } : {};
}

async function toError(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status})`;
  let upgrade = false;
  try {
    const body = await res.json();
    const d = body?.detail;
    if (typeof d === "string") message = d;
    else if (d && typeof d === "object" && typeof d.message === "string") {
      message = d.message;
      upgrade = Boolean(d.upgrade);
    } else if (Array.isArray(d)) message = "That request was not valid.";
  } catch {}
  if (res.status === 401) message = "Your session has expired. Please sign in again.";
  return new ApiError(res.status, message, upgrade);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(await authHeader()) };
  if (init.body && !(init.body instanceof FormData)) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, headers: { ...headers, ...(init.headers as object) } });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
  }
  if (!res.ok) throw await toError(res);
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export type ChatEvent =
  | { event: "meta"; data: { conversation_id: string; grounding: string; sources: Source[] } }
  | { event: "token"; data: { text: string } }
  | { event: "done"; data: { message_id: string; kind: string; citations: Source[]; invalid_citations: number[]; warning?: string } }
  | { event: "error"; data: { code: string; message: string } };

export type ChatBody = {
  message: string;
  conversation_id?: string | null;
  document_ids?: string[] | null;
  level?: Level | null;
};

/** POST /chat and yield its Server-Sent Events as they arrive. */
export async function* streamChat(body: ChatBody, signal: AbortSignal): AsyncGenerator<ChatEvent> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(await authHeader()) },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
  }
  if (!res.ok || !res.body) throw await toError(res);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
      }
      if (!data.length) continue;
      try {
        yield { event, data: JSON.parse(data.join("\n")) } as ChatEvent;
      } catch {
        /* ignore a malformed event rather than break the stream */
      }
    }
  }
}
