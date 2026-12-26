import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Sidebar } from "./Sidebar";

let path = "/";
const chats = Array.from({ length: 8 }, (_, i) => ({ id: `c${i}`, title: `Chat ${i}`, updated_at: "2026-12-26T00:00:00Z" }));
vi.mock("next/navigation", () => ({ usePathname: () => path, useRouter: () => ({ push: vi.fn() }) }));
vi.mock("./AppContext", () => ({ useApp: () => ({ conversations: chats, usage: null, refreshConversations: vi.fn() }) }));
vi.mock("./Pwa", () => ({ InstallButton: () => null }));
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ session: { user: { email: "a@x.edu.pk" } }, signOut: vi.fn() }) }));

afterEach(() => { cleanup(); path = "/"; });

const listed = () => screen.queryAllByRole("link", { name: /^Chat \d$/ }).map((l) => l.textContent);

describe("recent chats", () => {
  it("shows the newest five until asked for all", () => {
    render(<Sidebar onToggle={() => {}} onNavigate={() => {}} />);
    expect(listed()).toEqual(["Chat 0", "Chat 1", "Chat 2", "Chat 3", "Chat 4"]);
    fireEvent.click(screen.getByRole("button", { name: "Show all (8)" }));
    expect(listed()).toHaveLength(8);
    fireEvent.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(listed()).toHaveLength(5);
  });
  it("keeps the open chat listed even when it is older", () => {
    path = "/c/c7";
    render(<Sidebar onToggle={() => {}} onNavigate={() => {}} />);
    expect(listed()).toEqual(["Chat 0", "Chat 1", "Chat 2", "Chat 3", "Chat 4", "Chat 7"]);
  });
});
