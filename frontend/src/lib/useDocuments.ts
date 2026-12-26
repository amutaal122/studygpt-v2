"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Doc } from "./api";

const PENDING = new Set(["pending", "processing"]);

/** The student's documents. Polls while any is still being processed. */
export function useDocuments() {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [listed, setListed] = useState(false); // the list has arrived at least once, so a missing id is really gone
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setDocs(await api<Doc[]>("/documents"));
      setListed(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load documents.");
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    let alive = true;
    api<Doc[]>("/documents")
      .then((d) => { if (alive) { setDocs(d); setListed(true); } })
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

  const remove = useCallback(async (id: string): Promise<boolean> => {
    setError(null);
    try {
      await api<void>(`/documents/${id}`, { method: "DELETE" });
      setDocs((cur) => cur.filter((d) => d.id !== id));
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) {  // already gone: just drop it from the list
        setDocs((cur) => cur.filter((d) => d.id !== id));
        return true;
      }
      setError(e instanceof ApiError ? e.message : "Could not delete the document. Please try again.");
      return false;
    }
  }, []);

  /** Label a document with a subject (blank clears it). The list updates only once the server has saved it. */
  const setSubject = useCallback(async (id: string, subject: string): Promise<boolean> => {
    setError(null);
    try {
      const d = await api<Doc>(`/documents/${id}`, { method: "PATCH", body: JSON.stringify({ subject }) });
      setDocs((cur) => cur.map((x) => (x.id === id ? { ...x, subject: d.subject } : x)));
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save the subject. Please try again.");
      return false;
    }
  }, []);

  return { docs, loaded, listed, uploading, error, clearError: () => setError(null), refresh, upload, remove, setSubject };
}

export const isPending = (d: Doc) => PENDING.has(d.status);
