import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Markdown, { linkCitations } from "./MarkdownBody";

const src = (n: number) => ({ n, document_id: "d", chunk_id: "c", filename: `file${n}.txt`, page: n, heading: null, snippet: "" });

describe("linkCitations", () => {
  it("links valid markers and leaves out-of-range ones", () => {
    expect(linkCitations("A [1] and B [2] and C [9].", 2)).toBe("A [1](#cite-1) and B [2](#cite-2) and C [9].");
  });
  it("understands the bracket styles some models use", () => {
    expect(linkCitations("x 【1†L1-L3】 y ［2］", 2)).toBe("x [1](#cite-1) y [2](#cite-2)");
  });
  it("never touches code", () => {
    expect(linkCitations("use `a[1]` here\n```\nb[1]\n```\nbut [1]", 1)).toBe("use `a[1]` here\n```\nb[1]\n```\nbut [1](#cite-1)");
  });
  it("does nothing without sources", () => expect(linkCitations("see [1]", 0)).toBe("see [1]"));
});

describe("Markdown", () => {
  it("renders a citation as a badge with its file in the tooltip", () => {
    render(<Markdown text="Mitochondria make ATP [1]." sources={[src(1)]} />);
    expect(screen.getByTitle("file1.txt · page 1")).toHaveTextContent("1");
  });
  it("does not render raw HTML from the model or a document", () => {
    const { container } = render(<Markdown text={'hi <img src=x onerror="alert(1)"> <script>alert(1)</script>'} sources={[]} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });
});
