import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.fn();
vi.mock("@/lib/api", () => {
  class ApiError extends Error { constructor(public status: number, message: string, public upgrade = false) { super(message); } }
  return { ApiError, api: (...a: unknown[]) => api(...a) };
});
vi.mock("@/components/AppContext", () => ({ useApp: () => ({ refreshUsage: () => {} }) }));
const download = vi.fn();
vi.mock("@/lib/download", () => ({ downloadText: (...a: unknown[]) => download(...a) }));

import SettingsPage from "./page";

beforeEach(() => {
  api.mockReset();
  download.mockReset();
  api.mockImplementation(async (path: string) => (path === "/me/keys" ? { enabled: true, keys: [] } : { account: { id: "u" } }));
});

describe("Settings: your data", () => {
  it("downloads the export as a JSON file", async () => {
    render(<SettingsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /Download my data/ }));
    await waitFor(() => expect(download).toHaveBeenCalledTimes(1));
    expect(download.mock.calls[0][0]).toBe("studygpt-data.json");
    expect(JSON.parse(download.mock.calls[0][1] as string)).toEqual({ account: { id: "u" } });
  });

  it("deletes only after the word DELETE is typed", async () => {
    render(<SettingsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /Delete all my data/ }));
    const go = screen.getByRole("button", { name: /Delete everything/ }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Type DELETE/), { target: { value: "delete" } });
    expect(go.disabled).toBe(true); // case matters
    fireEvent.change(screen.getByLabelText(/Type DELETE/), { target: { value: "DELETE" } });
    expect(go.disabled).toBe(false);
    expect(api).not.toHaveBeenCalledWith("/me/delete-data", expect.anything());
  });

  it("cancel closes the confirmation and clears what was typed", async () => {
    render(<SettingsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /Delete all my data/ }));
    fireEvent.change(screen.getByLabelText(/Type DELETE/), { target: { value: "DELETE" } });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: /Delete all my data/ }));
    expect((screen.getByLabelText(/Type DELETE/) as HTMLInputElement).value).toBe("");
  });

  it("shows the error and stays when deleting fails", async () => {
    api.mockImplementation(async (path: string) => {
      if (path === "/me/keys") return { enabled: true, keys: [] };
      throw new (await import("@/lib/api")).ApiError(0, "Cannot reach the server.");
    });
    render(<SettingsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /Delete all my data/ }));
    fireEvent.change(screen.getByLabelText(/Type DELETE/), { target: { value: "DELETE" } });
    fireEvent.click(screen.getByRole("button", { name: /Delete everything/ }));
    expect(await screen.findByText(/Cannot reach the server/)).toBeTruthy();
    expect((screen.getByRole("button", { name: /Delete everything/ }) as HTMLButtonElement).disabled).toBe(false);
  });
});
