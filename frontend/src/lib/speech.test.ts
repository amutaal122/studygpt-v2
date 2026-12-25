import { describe, expect, it } from "vitest";
import { plainText, speechChunks, speechLang } from "./speech";

describe("speech helpers", () => {
  it("strips markdown, citations and code", () => {
    const md = "## Energy\n\n- **ATP** is made in [mitochondria](https://x.y) [1][2].\n- Ribosomes 【3†L1-L2】 build proteins.\n\n```py\nprint(1)\n```\n| a | b |\n|---|---|\n| 1 | 2 |";
    const t = plainText(md);
    expect(t).not.toMatch(/[#*\[\]【】`]|https|print/);
    expect(t).toContain("ATP is made in mitochondria");
    expect(t).toContain("Ribosomes build proteins");
  });

  it("splits long text at sentence ends within the limit", () => {
    const text = "One two three. ".repeat(40) + "x".repeat(500);
    const parts = speechChunks(text, 100);
    expect(parts.every((p) => p.length <= 100)).toBe(true);
    expect(parts.join(" ").replace(/\s+/g, "")).toBe(text.replace(/\s+/g, ""));
  });

  it("picks Urdu or Arabic voices only for that script", () => {
    expect(speechLang("Mitochondria make ATP.")).toBeUndefined();
    expect(speechLang("مائٹوکونڈریا خلیے کا پاور ہاؤس ہے۔")).toBe("ur-PK");
    expect(speechLang("الميتوكوندريا تنتج الطاقة")).toBe("ar");
  });
});
