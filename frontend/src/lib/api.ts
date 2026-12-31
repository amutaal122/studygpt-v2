export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Level = "school" | "university" | "competitive";
export type Source = {
  n: number;
  document_id: string;
  filename: string;
  page: number | null;
  heading: string | null;
  snippet?: string;
  library?: boolean;
  url?: string;
  license?: string;
};
export type Verification = { status: "supported" | "flagged" | "unavailable"; revised: boolean; unsupported: string[] };
export type Conversation = { id: string; title: string; updated_at: string };
export type Doc = {
  id: string;
  filename: string;
  extension: string;
  size_bytes: number;
  status: string;
  error: string | null;
  subject: string | null;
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
  own_keys: string[];
};
export type TodayTask = { plan_id: string; plan_title: string; days_left: number; task_id: string; kind: string; text: string; done: boolean };
export type Today = { date: string; cards_due: number; focus_minutes: number; tasks: TodayTask[] };
export type ShareKind = "summary" | "note" | "deck";
export type PublicItem =
  | { kind: "summary"; title: string; summary_kind: SummaryKind; content: string; sources: { n: number; filename: string; page: number | null }[]; updated_at: string }
  | { kind: "note"; title: string; content: string; updated_at: string }
  | { kind: "deck"; title: string; cards: { front: string; back: string; topic: string }[]; updated_at: string };
export type KeyProvider = "groq" | "gemini" | "openrouter";
export type StoredKey = { provider: KeyProvider; hint: string; usable: boolean };
export type KeysOut = { enabled: boolean; keys: StoredKey[] };
export type QuizQuestion = {
  id: string;
  ordinal: number;
  type: "mcq" | "tf" | "short";
  question: string;
  options: string[] | null;
  topic: string;
};
export type Quiz = { id: string; title: string; difficulty: string; requested: number; count: number; created_at: string; questions: QuizQuestion[] };
export type QuizListItem = { id: string; title: string; difficulty: string; created_at: string };
export type QuizResultItem = {
  question_id: string;
  ordinal: number;
  type: "mcq" | "tf" | "short";
  question: string;
  options: string[] | null;
  your_response: string;
  correct: boolean | null;
  correct_answer: string;
  explanation: string;
  feedback: string;
  graded_by: string;
  topic: string;
  source: { filename?: string; page?: number | null; quote?: string } | null;
};
export type QuizSubmitResult = {
  attempt_id: string;
  score: number;
  graded: number;
  total: number;
  pending: number;
  percentage: number | null;
  results: QuizResultItem[];
  by_topic: { topic: string; correct: number; total: number; accuracy: number }[];
  weak_topics: string[];
};
export type QuizAnalyticsTopic = { topic: string; correct: number; total: number; accuracy: number; trend: "improving" | "declining" | "stable" };
export type QuizAnalytics = {
  attempts_total: number;
  average_score: number;
  best_score: number;
  scores_over_time: { date: string; score: number; quiz_title: string }[];
  by_difficulty: Record<string, { attempts: number; avg_score: number }>;
  by_topic: QuizAnalyticsTopic[];
  recent_streaks: { current_correct: number; best_correct: number };
};
export type Progress = {
  streak: { current_days: number; longest_days: number; studied_today: boolean };
  activity: { date: string; reviews: number; quizzes: number; questions: number }[];
  flashcards: FlashStats;
  quizzes: { attempts_30d: number; average_percent_30d: number | null; weak_topics: WeakTopic[] };
  documents_ready: number;
};
export type NoteItem = { id: string; title: string; preview: string; pinned: boolean; updated_at: string };
export type Note = { id: string; title: string; content: string; pinned: boolean; updated_at: string; created_at: string };
export type PlanTask = { id: string; kind: "study" | "flashcards" | "revise" | "quiz"; text: string; done: boolean };
export type PlanDay = { date: string; minutes: number; tasks: PlanTask[] };
export type PlanItem = {
  id: string; title: string; exam_date: string; days_left: number; minutes_per_day: number;
  progress: { done: number; total: number }; created_at: string;
};
export type Plan = PlanItem & { topics: { name: string; weight: number }[]; document_ids: string[]; days: PlanDay[]; today: string };
export type FocusSession = { id: string; minutes: number; label: string; plan_id: string | null; task_id: string | null; started_at: string };
export type Highlight = {
  id: string; document_id: string; text: string; color: string;
  note: string | null; page_or_chunk: number | null; created_at: string;
};
export type HighlightCreate = { document_id: string; text: string; color?: string; note?: string | null; page_or_chunk?: number | null };
export type HighlightPatch = { note?: string | null; color?: string };

export function logStudySession(activity: "quiz" | "flashcards" | "notes" | "focus", seconds: number, metadata?: Record<string, unknown>) {
  const duration_seconds = Math.min(86400, Math.round(seconds));
  if (duration_seconds < 5) return;
  const started_at = new Date(Date.now() - duration_seconds * 1000).toISOString();
  api("/study-sessions", { method: "POST", body: JSON.stringify({ activity_type: activity, started_at, duration_seconds, metadata }) }).catch(() => {});
}

export async function createHighlight(body: HighlightCreate): Promise<Highlight> {
  return api<Highlight>("/highlights", { method: "POST", body: JSON.stringify(body) });
}
export async function listHighlights(documentId?: string): Promise<Highlight[]> {
  const q = documentId ? `?document_id=${documentId}` : "";
  return api<Highlight[]>(`/highlights${q}`);
}
export async function updateHighlight(id: string, body: HighlightPatch): Promise<Highlight> {
  return api<Highlight>(`/highlights/${id}`, { method: "PATCH", body: JSON.stringify(body) });
}
export async function deleteHighlight(id: string): Promise<void> {
  return api<void>(`/highlights/${id}`, { method: "DELETE" });
}
export async function exportHighlights(): Promise<{ markdown: string }> {
  return api<{ markdown: string }>("/highlights/export");
}
export type FocusStats = { today_minutes: number; week: { sessions: number; minutes: number }; month: { sessions: number; minutes: number }; per_day: Record<string, number> };
export type NoteAction = "rewrite" | "expand" | "explain" | "simplify" | "fix";
export type WeakTopic = { topic: string; correct: number; total: number; accuracy: number; weak: boolean };

export type DeckListItem = { id: string; title: string; created_at: string; cards: number; due: number; share_token?: string | null };
export type Card = {
  id: string;
  deck_id: string;
  front: string;
  back: string;
  topic: string;
  source: { filename?: string; page?: number | null; quote?: string } | null;
  due_at: string;
  interval_days: number;
  repetitions: number;
  lapses: number;
  new: boolean;
  next_intervals?: Record<"again" | "hard" | "good" | "easy", string>;
};
export type DeckDetail = { id: string; title: string; cards: Card[] };
export type FlashStats = { cards: number; due: number; new: number; reviewed_today: number; reviews_30d: number; retention_30d: number | null };

export type StudySessionItem = {
  id: string; activity_type: "quiz" | "flashcards" | "notes" | "focus";
  started_at: string; duration_seconds: number;
  metadata: Record<string, unknown> | null; created_at: string;
};
export type StudyStats = {
  today_minutes: number; week_minutes: number; streak_days: number;
  by_activity: Record<string, number>;
  daily_breakdown: { date: string; minutes: number }[];
  heatmap: { date: string; minutes: number }[];
};
export type LibraryHealth = { ready: number; total: number; last_updated: string | null; problems: { title: string; serving_older_copy: boolean }[] };
export type Coach = {
  goal: { minutes: number; today_minutes: number; met: boolean; streak_days: number };
  action: { kind: string; title: string; why: string; href: string; button: string; technique: { name: string; how: string } };
  exam: { plan_id: string; title: string; days_left: number } | null;
  forecast: { date: string; cards: number }[];
  weak_topics: { topic: string; accuracy: number }[];
};

export type CustomQuestionIn = {
  text: string; type: "mcq" | "true_false" | "short_answer";
  choices: string[] | null; correct_answer: string; topic: string | null;
};
export type CustomQuizBody = { title: string; questions: CustomQuestionIn[] };
export type CustomQuizOut = { id: string; title: string; is_custom: boolean; count: number; created_at: string; questions: (QuizQuestion & { answer?: string })[] };

export async function createCustomQuiz(body: CustomQuizBody) {
  return api<CustomQuizOut>("/quizzes/custom", { method: "POST", body: JSON.stringify(body) });
}
export async function listCustomQuizzes() {
  return api<{ id: string; title: string; is_custom: boolean; created_at: string }[]>("/quizzes/custom");
}
export async function updateCustomQuiz(id: string, body: CustomQuizBody) {
  return api<CustomQuizOut>(`/quizzes/custom/${id}`, { method: "PUT", body: JSON.stringify(body) });
}

export type QuizBookmark = {
  id: string; note: string | null; created_at: string;
  question: { id: string; type: string; question: string; options: string[]; answer: string; topic: string; explanation: string };
  quiz_title: string;
};
export async function bookmarkQuestion(questionId: string, note?: string) {
  return api<{ id: string; question_id: string; note: string | null; created_at: string }>(
    `/quizzes/bookmarks/${questionId}`, { method: "POST", body: JSON.stringify({ note: note ?? null }) });
}
export async function unbookmarkQuestion(questionId: string) {
  return api<void>(`/quizzes/bookmarks/${questionId}`, { method: "DELETE" });
}
export async function listBookmarks(limit = 50, offset = 0) {
  return api<QuizBookmark[]>(`/quizzes/bookmarks?limit=${limit}&offset=${offset}`);
}

export type DifficultyStats = { attempts: number; avg_score: number; trend: "up" | "down" | "stable" | null };
export type DifficultyRecommendation = { recommended: "easy" | "medium" | "hard"; reason: string; by_difficulty: Record<string, DifficultyStats> };

export type SharedDeck = { title: string; card_count: number; cards: { front: string; back: string }[] };
export async function shareDeck(deckId: string) {
  return api<{ share_url: string }>(`/flashcards/decks/${deckId}/share`, { method: "POST" });
}
export async function unshareDeck(deckId: string) {
  return api<void>(`/flashcards/decks/${deckId}/share`, { method: "DELETE" });
}
export async function getSharedDeck(token: string) {
  return api<SharedDeck>(`/flashcards/shared/${token}`);
}
export async function cloneSharedDeck(token: string) {
  return api<{ id: string; title: string }>(`/flashcards/shared/${token}/clone`, { method: "POST" });
}

export type NoteTemplate = { id: string; name: string; description: string; content: string };

export type SummaryKind = "brief" | "detailed" | "study_guide" | "guide" | "past_paper" | "mind_map" | "audio" | "predicted";
export type SummaryItem = { id: string; title: string; kind: SummaryKind; created_at: string };
export type Summary = SummaryItem & {
  content: string;
  sources: Source[];
  coverage: { sections_used: number; sections_total: number };
  cached?: boolean;
};

export type StoredMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  kind: string;
  citations: Source[];
  suggestions: string[] | null;
  verification?: Verification | null;
  feedback?: Rating | null;
};

export type Rating = "up" | "wrong" | "unclear" | "off_source" | "other";

export async function rateAnswer(messageId: string, rating: Rating | null): Promise<void> {
  return api<void>(`/messages/${messageId}/feedback`, { method: "PUT", body: JSON.stringify({ rating }) });
}

/** An API error with a message that is safe to show the student. */
export class ApiError extends Error {
  constructor(public status: number, message: string, public upgrade = false) {
    super(message);
  }
}

/** Fired when the sign-in has ended and could not be renewed. */
export const SIGNED_OUT = "studygpt:signed-out";

let renewing: Promise<boolean> | null = null;

/** Renew the sign-in cookies. Requests that fail together share one renewal. */
function renew(): Promise<boolean> {
  renewing ??= fetch(`${API_URL}/auth/refresh`, { method: "POST", credentials: "include" })
    .then((r) => {
      if (r.status === 401) window.dispatchEvent(new Event(SIGNED_OUT));
      return r.ok;
    })
    .catch(() => false)
    .finally(() => { renewing = null; });
  return renewing;
}

/** fetch with the sign-in cookies. A 401 is renewed and repeated once, never more. */
async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const go = () => fetch(`${API_URL}${path}`, { ...init, credentials: "include" });
  const res = await go();
  if (res.status !== 401 || path.startsWith("/auth/") || !(await renew())) return res;
  return go();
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
  const headers: Record<string, string> = {};
  if (init.body && !(init.body instanceof FormData)) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await send(path, { ...init, headers: { ...headers, ...(init.headers as object) } });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
  }
  if (!res.ok) throw await toError(res);
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

/** Download one of the student's own uploads (needs the sign-in header, so a plain link will not do). */
export async function fetchMyFile(documentId: string): Promise<Blob> {
  let res: Response;
  try {
    res = await send(`/me/files/${encodeURIComponent(documentId)}`);
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
  }
  if (!res.ok) throw await toError(res);
  return res.blob();
}

export type ChatEvent =
  | { event: "meta"; data: { conversation_id: string; grounding: string; sources: Source[] } }
  | { event: "token"; data: { text: string } }
  | { event: "done"; data: { message_id: string; kind: string; citations: Source[]; invalid_citations: number[]; warning?: string; content?: string; verification?: Verification } }
  | { event: "checking"; data: { message_id: string; citations: Source[] } }
  | { event: "error"; data: { code: string; message: string } };

export type ChatBody = {
  message: string;
  conversation_id?: string | null;
  document_ids?: string[] | null;
  level?: Level | null;
  mode?: "tutor" | "simple" | "steps" | "exam" | "socratic";
  use_library?: boolean;
};

export async function* sseStream(path: string, body: unknown, signal: AbortSignal): AsyncGenerator<{ event: string; data: unknown }> {
  let res: Response;
  try {
    res = await send(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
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
        yield { event, data: JSON.parse(data.join("\n")) };
      } catch {
        /* ignore a malformed event rather than break the stream */
      }
    }
  }
}

/** POST /chat and yield its Server-Sent Events as they arrive. */
export async function* streamChat(body: ChatBody, signal: AbortSignal): AsyncGenerator<ChatEvent> {
  for await (const ev of sseStream("/chat", body, signal)) yield ev as ChatEvent;
}

export type GuideEvent =
  | { event: "stage"; data: { n: number; title: string } }
  | { event: "section"; data: { n: number; title: string; markdown: string } }
  | { event: "done"; data: { id: string; title: string; content: string | null; sources: Source[]; cached: boolean } }
  | { event: "error"; data: { message: string } };

/** POST /guides/stream: a staged study guide, delivered one finished stage at a time. */
export async function* streamGuide(body: { document_ids?: string[] | null; level?: Level | null }, signal: AbortSignal): AsyncGenerator<GuideEvent> {
  for await (const ev of sseStream("/guides/stream", body, signal)) yield ev as GuideEvent;
}

/** Download an authenticated file (e.g. the Anki export) through a temporary link. */
export async function download(path: string, filename: string): Promise<void> {
  const res = await send(path);
  if (!res.ok) throw await toError(res);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export type LibrarySourceItem = {
  slug: string; title: string; subject: string; url: string;
  license: string; license_url: string; attribution: string;
  fetched_at: string | null; status: string;
};
export type LibraryHit = {
  source_slug: string; title: string; url: string; license: string; attribution: string;
  heading: string | null; snippet: string; score: number;
};
export const listLibrarySources = () => api<LibrarySourceItem[]>("/library/sources");
export const searchLibrary = (q: string, subject?: string | null, limit = 20) =>
  api<LibraryHit[]>(`/library/search?q=${encodeURIComponent(q)}${subject ? `&subject=${encodeURIComponent(subject)}` : ""}&limit=${limit}`);
