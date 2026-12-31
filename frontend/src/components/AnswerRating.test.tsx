import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnswerRating } from "./AnswerRating";

const rate = vi.fn(async () => {});
vi.mock("@/lib/api", () => ({ rateAnswer: (...a: unknown[]) => rate(...(a as [])) }));

afterEach(() => { cleanup(); rate.mockReset(); rate.mockImplementation(async () => {}); });

const pressed = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed");

describe("AnswerRating", () => {
  it("sends a thumbs up, and takes it back on a second press", async () => {
    render(<AnswerRating serverId="m1" />);
    fireEvent.click(screen.getByRole("button", { name: "Good answer" }));
    expect(pressed("Good answer")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Good answer" }));
    await waitFor(() => expect(rate).toHaveBeenLastCalledWith("m1", null));
  });

  it("asks what was wrong after a thumbs down", async () => {
    render(<AnswerRating serverId="m1" />);
    fireEvent.click(screen.getByRole("button", { name: "Bad answer" }));
    fireEvent.click(screen.getByRole("button", { name: "Hard to follow" }));
    await waitFor(() => expect(rate).toHaveBeenLastCalledWith("m1", "unclear"));
    expect(screen.queryByRole("button", { name: "Wrong" })).toBeNull();
  });

  it("shows an earlier rating, and undoes a change that could not be sent", async () => {
    rate.mockImplementation(async () => { throw new Error("offline"); });
    render(<AnswerRating serverId="m1" feedback="up" />);
    fireEvent.click(screen.getByRole("button", { name: "Bad answer" }));
    await screen.findByRole("alert");
    expect(pressed("Good answer")).toBe("true");
  });
});
