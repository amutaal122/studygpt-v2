import { describe, expect, it } from "vitest";
import { noteFromAnswer } from "./saveNote";

const src = [{ n: 1, filename: "cells.pdf", page: 3 }, { n: 2, filename: "dna.txt", page: null }, { n: 3, filename: "unused.txt", page: 1 }];

describe("noteFromAnswer", () => {
  it("titles the note with the question and lists only the cited sources", () => {
    const n = noteFromAnswer("What makes ATP?", "Mitochondria make ATP [1]. DNA stores genes [2].", src);
    expect(n.title).toBe("What makes ATP?");
    expect(n.content).toContain("**Question:** What makes ATP?");
    expect(n.content).toContain("- [1] cells.pdf, p. 3\n- [2] dna.txt");
    expect(n.content).not.toContain("unused.txt");
  });

  it("without a question, uses the answer's first line, and no sources section when nothing is cited", () => {
    const n = noteFromAnswer(undefined, "## Cell energy\n\nIt comes from glucose.", src);
    expect(n.title).toBe("Cell energy");
    expect(n.content).not.toContain("Sources");
    expect(n.content).not.toContain("Question");
  });

  it("keeps long or multi-line questions to one short title", () => {
    const n = noteFromAnswer("Explain\n  the   whole " + "thing ".repeat(40), "x", []);
    expect(n.title.length).toBeLessThanOrEqual(120);
    expect(n.title).not.toContain("\n");
  });
});
