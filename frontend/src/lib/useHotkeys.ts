import { useEffect } from "react";
import { useRouter } from "next/navigation";

/**
 * Global keyboard shortcuts:
 * - Ctrl/Cmd+K → go to search
 * - Ctrl/Cmd+N → new chat
 * - Escape → call onEscape (close sidebar on mobile)
 */
export function useHotkeys(onEscape?: () => void) {
  const router = useRouter();
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey;
      // Ignore when typing in an input/textarea/contenteditable
      const tag = (e.target as HTMLElement)?.tagName;
      const editable = tag === "INPUT" || tag === "TEXTAREA" || (e.target as HTMLElement)?.isContentEditable;

      if (mod && e.key === "k") {
        e.preventDefault();
        router.push("/search");
        return;
      }
      if (mod && e.key === "n" && !e.shiftKey) {
        e.preventDefault();
        router.push("/");
        return;
      }
      if (e.key === "Escape" && !editable) {
        onEscape?.();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [router, onEscape]);
}
