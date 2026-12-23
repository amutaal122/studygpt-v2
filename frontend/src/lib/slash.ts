import type { Level } from "./api";

export type AnswerMode = "tutor" | "simple" | "steps" | "exam" | "socratic";

export type SlashCommand = { name: string; hint: string; group: "Answer style" | "Study level" | "Document" | "Go to" } & (
  | { kind: "mode"; mode: AnswerMode }
  | { kind: "level"; level: Level }
  | { kind: "go"; href: string }
  | { kind: "guide" }
);

export const MODE_LABEL: Record<AnswerMode, string> = {
  tutor: "Tutor",
  simple: "Simple",
  steps: "Step by step",
  exam: "Exam answer",
  socratic: "Socratic",
};

export const COMMANDS: SlashCommand[] = [
  { name: "simple", hint: "Explain like I'm 10", group: "Answer style", kind: "mode", mode: "simple" },
  { name: "steps", hint: "Numbered steps with a final answer", group: "Answer style", kind: "mode", mode: "steps" },
  { name: "exam", hint: "Model exam answer with common mistakes", group: "Answer style", kind: "mode", mode: "exam" },
  { name: "socratic", hint: "Guide me with questions instead of answering", group: "Answer style", kind: "mode", mode: "socratic" },
  { name: "tutor", hint: "Back to the normal tutor style", group: "Answer style", kind: "mode", mode: "tutor" },
  { name: "school", hint: "Use school level", group: "Study level", kind: "level", level: "school" },
  { name: "university", hint: "Use university level", group: "Study level", kind: "level", level: "university" },
  { name: "competitive", hint: "Use competitive-exam level", group: "Study level", kind: "level", level: "competitive" },
  { name: "guide", hint: "Deep study guide: summary, research, teacher focus, predicted questions", group: "Document", kind: "guide" },
  { name: "quiz", hint: "Open quizzes", group: "Go to", kind: "go", href: "/quiz" },
  { name: "flashcards", hint: "Open flashcards", group: "Go to", kind: "go", href: "/flashcards" },
  { name: "summary", hint: "Open summaries", group: "Go to", kind: "go", href: "/summaries" },
  { name: "documents", hint: "Open your documents", group: "Go to", kind: "go", href: "/documents" },
  { name: "new", hint: "Start a new chat", group: "Go to", kind: "go", href: "/" },
];

/** The command being typed: input like "/st" with no space yet. null when the input is not a slash command. */
export function slashQuery(input: string): string | null {
  return /^\/[a-z]*$/i.test(input) ? input.slice(1).toLowerCase() : null;
}

export function matchCommands(query: string | null): SlashCommand[] {
  return query === null ? [] : COMMANDS.filter((c) => c.name.startsWith(query));
}
