import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { PwaSetup } from "@/components/Pwa";
import { AuthProvider } from "@/lib/auth";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
// Only code uses it: fetched when a page shows code, not before every page.
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"], preload: false });

export const metadata: Metadata = {
  title: "StudyGPT",
  description: "Study from your own notes: chat, summaries, flashcards and quizzes with citations.",
  applicationName: "StudyGPT",
  icons: { apple: "/icons/apple-touch-icon.png" },
  // "black": an opaque bar above the app; "black-translucent" would draw the page under the iPhone status bar.
  appleWebApp: { capable: true, title: "StudyGPT", statusBarStyle: "black" },
};

export const viewport: Viewport = { themeColor: "#000000", colorScheme: "dark" };

// Old-style JavaScript on purpose: it must run in browsers too old for the app, and say so instead of a blank page.
const BROWSER_CHECK = `(function(){if(window.CSSLayerBlockRule&&CSS.supports("translate","1px")&&window.ReadableStream&&"noModule" in document.createElement("script"))return;
var d=document.createElement("p");d.setAttribute("role","alert");d.style.cssText="margin:0;padding:12px;background:#fde68a;color:#000;font:16px sans-serif;text-align:center";
d.appendChild(document.createTextNode("Your browser is too old for StudyGPT. Please update it, or use a current Chrome, Edge, Firefox or Safari."));
document.body.insertBefore(d,document.body.firstChild)})()`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="h-dvh">
        <noscript>StudyGPT needs JavaScript. Please turn it on in your browser settings and reload.</noscript>
        <PwaSetup />
        <AuthProvider>{children}</AuthProvider>
        <script dangerouslySetInnerHTML={{ __html: BROWSER_CHECK }} />
      </body>
    </html>
  );
}
