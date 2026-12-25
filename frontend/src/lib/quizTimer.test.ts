import { describe, expect, it } from "vitest";
import { describeTotal, formatClock, secondsLeft, totalSeconds, urgency } from "./quizTimer";

describe("quiz timer", () => {
  it("gives the whole quiz its pace for every question, or none when untimed", () => {
    expect(totalSeconds(60, 5)).toBe(300);
    expect(totalSeconds(0, 5)).toBeNull();
    expect(totalSeconds(60, 0)).toBeNull();
  });

  it("counts down from the clock and never goes negative", () => {
    expect(secondsLeft(10_000, 0)).toBe(10);
    expect(secondsLeft(10_000, 9_001)).toBe(1);
    expect(secondsLeft(10_000, 10_000)).toBe(0);
    expect(secondsLeft(10_000, 99_000)).toBe(0);
  });

  it("formats minutes and hours", () => {
    expect(formatClock(75)).toBe("1:15");
    expect(formatClock(9)).toBe("0:09");
    expect(formatClock(3725)).toBe("1:02:05");
    expect(formatClock(-4)).toBe("0:00");
  });

  it("describes the total in plain words", () => {
    expect(describeTotal(60)).toBe("60 seconds");
    expect(describeTotal(300)).toBe("about 5 minutes");
    expect(describeTotal(100)).toBe("about 2 minutes");
  });

  it("looks calmer on long quizzes and urgent at the end", () => {
    expect(urgency(600, 1200)).toBe("calm");
    expect(urgency(50, 1200)).toBe("low");
    expect(urgency(14, 1200)).toBe("critical");
    expect(urgency(40, 150)).toBe("calm"); // a short quiz: a fifth of 150s is 30s
    expect(urgency(25, 150)).toBe("low");
  });
});
