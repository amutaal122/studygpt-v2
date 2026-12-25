import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => { vi.doUnmock("./MarkdownBody"); vi.resetModules(); });

describe("Markdown", () => {
  it("shows the text at once, then the formatted version", async () => {
    const { Markdown } = await import("./Markdown");
    render(<Markdown text="**bold** move" sources={[]} />);
    expect(screen.getByText("**bold** move")).toBeInTheDocument();
    // The first import of the renderer can take several seconds on a busy machine.
    expect((await screen.findByText("bold", undefined, { timeout: 25_000 })).tagName).toBe("STRONG");
  }, 30_000);

  it("keeps the plain text when the browser cannot run the renderer", async () => {
    const load = vi.fn(() => { throw new SyntaxError("Invalid regular expression"); });
    vi.doMock("./MarkdownBody", load);
    const { Markdown } = await import("./Markdown");
    render(<Markdown text="**bold** move" sources={[]} />);
    await vi.waitFor(() => expect(load).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.getByText("**bold** move")).toBeInTheDocument();
  });
});
