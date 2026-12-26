import { describe, expect, it } from "vitest";
import { plainMath } from "./plainMath";

describe("plainMath", () => {
  it("turns what the models actually write into plain symbols", () => {
    expect(plainMath("Acceleration ($a$) is $a = g \\times \\sin(\\theta)$, with $g = 9.8\\text{ m/s}^2$."))
      .toBe("Acceleration (a) is a = g × sin(θ), with g = 9.8 m/s².");
    expect(plainMath("$$t = \\sqrt{\\frac{2s}{a}} \\approx 1.43$$")).toBe("t = √(2s/a) ≈ 1.43");
    expect(plainMath("\\(6CO_2 \\rightarrow C_{6}H_{12}O_6\\) at $30^\\circ$")).toBe("6CO₂ → C₆H₁₂O₆ at 30°");
  });
  it("keeps a citation or a note written with escaped brackets", () => {
    const text = "Plants make glucose \\[1\\] using light \\(see page 2\\).";
    expect(plainMath(text)).toBe(text);
  });
  it("leaves money and ordinary text alone", () => {
    const money = "It costs $5 today and $10 tomorrow. Keys look like a_b.";
    expect(plainMath(money)).toBe(money);
  });
});
