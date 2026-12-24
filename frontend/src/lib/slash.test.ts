import { describe, expect, it } from "vitest";
import { COMMANDS, matchCommands, slashQuery } from "./slash";

describe("slashQuery", () => {
  it("recognises a command being typed", () => {
    expect(slashQuery("/")).toBe("");
    expect(slashQuery("/St")).toBe("st");
  });
  it("ignores anything that is not just a slash command", () => {
    for (const v of ["", "hello", "what is /etc?", "/steps now", "/ steps", "/1"]) expect(slashQuery(v)).toBeNull();
  });
});

describe("matchCommands", () => {
  it("returns nothing when no command is being typed", () => expect(matchCommands(null)).toEqual([]));
  it("lists every command for a bare slash", () => expect(matchCommands("")).toHaveLength(COMMANDS.length));
  it("matches by prefix", () => {
    expect(matchCommands("s").map((c) => c.name)).toEqual(["simple", "steps", "socratic", "school", "summary"]);
    expect(matchCommands("zzz")).toEqual([]);
  });
  it("has unique command names", () => {
    const names = COMMANDS.map((c) => c.name);
    expect(new Set(names).size).toBe(names.length);
  });
});
