import { describe, expect, it } from "vitest";
import { countNodes, parseMindMap } from "./mindmap";

describe("parseMindMap", () => {
  it("builds the tree from indentation and pulls out citations", () => {
    const t = parseMindMap("- Cell biology [1]\n  - Mitochondria [1][3]\n    - Make most of the ATP [1]\n  - Ribosomes [2]");
    expect(t).toHaveLength(1);
    expect(t[0]).toMatchObject({ label: "Cell biology", cites: [1] });
    expect(t[0].children.map((c) => c.label)).toEqual(["Mitochondria", "Ribosomes"]);
    expect(t[0].children[0].cites).toEqual([1, 3]);
    expect(t[0].children[0].children[0].label).toBe("Make most of the ATP");
    expect(countNodes(t)).toBe(4);
  });
  it("copes with other bullet styles, tabs, 4-space indents, CRLF and other citation brackets", () => {
    const t = parseMindMap("* Root 【1†L1-L3】\r\n\t+ Branch ［2］\r\n\t\t1. Leaf 〔3〕");
    expect(t[0].children[0].children[0]).toMatchObject({ label: "Leaf", cites: [3] });
    expect(parseMindMap("- A\n    - B\n        - C")[0].children[0].children[0].label).toBe("C");
  });
  it("returns several roots when the model wrote more than one, and ignores prose", () => {
    const t = parseMindMap("Here is your map:\n- One [1]\n- Two [2]\n  - Child\nthanks");
    expect(t.map((n) => n.label)).toEqual(["One", "Two"]);
    expect(t[1].children).toHaveLength(1);
  });
  it("attaches a line that dedents irregularly to the closest shallower parent", () => {
    const t = parseMindMap("- Root\n    - Deep\n  - Shallower\n- Next");
    expect(t[0].children.map((c) => c.label)).toEqual(["Deep", "Shallower"]);
    expect(t[1].label).toBe("Next");
  });
  it("is empty for text without bullets, and strips emphasis markers", () => {
    expect(parseMindMap("just a paragraph")).toEqual([]);
    expect(parseMindMap("- **Bold** and `code`")[0].label).toBe("Bold and code");
  });
});
