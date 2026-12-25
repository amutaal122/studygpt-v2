import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.fn();
const signOut = vi.fn();
vi.mock("@/lib/api", () => {
  class ApiError extends Error { constructor(public status: number, message: string, public upgrade = false) { super(message); } }
  return { ApiError, api: (...a: unknown[]) => api(...a) };
});
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ session: { user: { email: "a@gmail.com" } }, signOut }) }));

import { StudentGate } from "./StudentGate";

beforeEach(() => { api.mockReset(); signOut.mockReset(); });

describe("StudentGate", () => {
  it("shows the app to an allowed account", async () => {
    api.mockResolvedValue({ allowed: true });
    render(<StudentGate>the app</StudentGate>);
    expect(await screen.findByText("the app")).toBeTruthy();
  });

  it("explains the rule to everyone else and keeps their data and sign-out reachable", async () => {
    api.mockResolvedValue({ allowed: false });
    render(<StudentGate>the app</StudentGate>);
    expect(await screen.findByText(/for students only/)).toBeTruthy();
    expect(screen.queryByText("the app")).toBeNull();
    expect(screen.getByText("a@gmail.com")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Download my data/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Delete all my data/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Use a different email/ }));
    expect(signOut).toHaveBeenCalled();
  });

  it("does not lock students out when the check cannot be made", async () => {
    api.mockRejectedValue(new Error("offline"));
    render(<StudentGate>the app</StudentGate>);
    expect(await screen.findByText("the app")).toBeTruthy();
  });
});
