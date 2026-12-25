import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Heatmap, step } from "./Heatmap";

describe("Heatmap", () => {
  it("steps at the labelled boundaries", () => {
    expect([0, 0.5, 14.9, 15, 30, 59.9, 60].map(step)).toEqual([0, 1, 1, 2, 3, 3, 4]);
  });
  it("starts the grid on a Monday and lists only studied days", () => {
    // 2026-01-07 is a Wednesday, so two blanks come first
    render(<Heatmap days={[{ date: "2026-01-07", minutes: 0 }, { date: "2026-01-08", minutes: 20 }]} />);
    expect(screen.getByRole("img", { name: "You studied on 1 of the last 2 days" }).children.length).toBe(4);
    expect(screen.getAllByText("20 min").length).toBe(1);
  });
});
