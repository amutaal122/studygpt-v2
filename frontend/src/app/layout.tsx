import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { PwaSetup } from "@/components/Pwa";
import { AuthProvider } from "@/lib/auth";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "StudyGPT",
  description: "Study from your own notes: chat, summaries, flashcards and quizzes with citations.",
  applicationName: "StudyGPT",
  icons: { apple: "/icons/apple-touch-icon.png" },
  // "black": an opaque bar above the app; "black-translucent" would draw the page under the iPhone status bar.
  appleWebApp: { capable: true, title: "StudyGPT", statusBarStyle: "black" },
};

export const viewport: Viewport = { themeColor: "#000000", colorScheme: "dark" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="h-dvh">
        <PwaSetup />
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
