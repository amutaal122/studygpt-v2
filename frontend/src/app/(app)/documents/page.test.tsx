import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const remove = vi.fn(async () => true);
const doc = (id: string, subject: string) => ({ id, subject, filename: `${id}.txt`, status: "ready", size_bytes: 10 });

vi.mock("@/lib/useDocuments", () => ({
  isPending: () => false,
  useDocuments: () => ({
    docs: [doc("maths", "Maths"), doc("bio", "Biology")],
    loaded: true, uploading: false, error: null, upload: vi.fn(), remove, setSubject: vi.fn(),
  }),
}));

import DocumentsPage from "./page";

describe("bulk delete", () => {
  it("leaves alone ticked files that the subject filter is hiding", async () => {
    window.confirm = () => true;
    render(<DocumentsPage />);
    fireEvent.click(screen.getByLabelText("Select all documents"));
    fireEvent.click(screen.getByRole("button", { name: "Maths (1)" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete 1" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("maths"));
    expect(remove).toHaveBeenCalledTimes(1);
  });
});
