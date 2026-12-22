"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Doc } from "./api";

const PENDING = new Set(["pending", "processing"]);

/** The student's documents. Polls while any is still being processed. */
export function useDocuments() {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setDocs(await api<Doc[]>("/documents"));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load documents.");
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    let alive = true;
    api<Doc[]>("/documents")
      .then((d) => alive && setDocs(d))
      .catch((e) => alive && setError(e instanceof ApiError ? e.message : "Could not load documents."))
      .finally(() => alive && setLoaded(true));
    return () => { alive = false; };
  }, []);

  const anyPending = docs.some((d) => PENDING.has(d.status));
  useEffect(() => {
    if (!anyPending) return;
    const t = setInterval(refresh, 3000);
    return () => clearInterval(t);
  }, [anyPending, refresh]);

  const upload = useCallback(async (file: File): Promise<boolean> => {
    setUploading(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      await api<Doc>("/documents", { method: "POST", body: form });
      await refresh();
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Upload failed. Please try again.");
      return false;
    } finally {
      setUploading(false);
    }
  }, [refresh]);

  return { docs, loaded, uploading, error, clearError: () => setError(null), refresh, upload };
}

export const isPending = (d: Doc) => PENDING.has(d.status);
