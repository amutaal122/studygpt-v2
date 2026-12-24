import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "StudyGPT",
    short_name: "StudyGPT",
    description: "Study from your own notes: chat, summaries, flashcards and quizzes with citations.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#000000",
    theme_color: "#000000",
    categories: ["education"],
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    // Long-press the app icon for these.
    shortcuts: [
      { name: "New chat", url: "/", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
      { name: "Study flashcards", short_name: "Flashcards", url: "/flashcards/study", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
      { name: "Take a quiz", short_name: "Quiz", url: "/quiz", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
      { name: "Focus timer", short_name: "Focus", url: "/focus", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
    ],
  };
}
