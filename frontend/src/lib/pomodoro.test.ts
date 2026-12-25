import { describe, expect, it } from "vitest";
import { DEFAULT_CONFIG, fmt, initialState, nextPhase, phaseLabel, phaseMinutes } from "./pomodoro";

describe("pomodoro", () => {
  const c = DEFAULT_CONFIG;

  it("initialState starts at work round 1", () => {
    const s = initialState();
    expect(s.phase).toBe("work");
    expect(s.round).toBe(1);
    expect(s.secondsLeft).toBe(25 * 60);
    expect(s.running).toBe(false);
    expect(s.done).toBe(false);
  });

  it("work → break → work cycle", () => {
    let s = initialState();
    s = nextPhase(s, c); // work round 1 done → break
    expect(s.phase).toBe("break");
    expect(s.secondsLeft).toBe(5 * 60);
    s = nextPhase(s, c); // break done → work round 2
    expect(s.phase).toBe("work");
    expect(s.round).toBe(2);
    expect(s.secondsLeft).toBe(25 * 60);
  });

  it("4th work round → long break → done", () => {
    let s = initialState();
    for (let i = 0; i < 3; i++) {
      s = nextPhase(s, c); // work → break
      s = nextPhase(s, c); // break → work
    }
    expect(s.round).toBe(4);
    s = nextPhase(s, c); // 4th work → long break
    expect(s.phase).toBe("long_break");
    expect(s.secondsLeft).toBe(15 * 60);
    s = nextPhase(s, c); // long break → done
    expect(s.done).toBe(true);
  });

  it("fmt formats seconds as MM:SS", () => {
    expect(fmt(0)).toBe("00:00");
    expect(fmt(61)).toBe("01:01");
    expect(fmt(3600)).toBe("60:00");
  });

  it("phaseLabel and phaseMinutes", () => {
    expect(phaseLabel("work")).toBe("Work");
    expect(phaseLabel("break")).toBe("Break");
    expect(phaseLabel("long_break")).toBe("Long break");
    expect(phaseMinutes("work", c)).toBe(25);
    expect(phaseMinutes("break", c)).toBe(5);
    expect(phaseMinutes("long_break", c)).toBe(15);
  });
});
