import { useNavigate, useSearch } from "@tanstack/react-router";
import { useCallback } from "react";

/** What the address of the page keeps (`/ui/work?sel=<ref>&kind=<name>`): the selected entity and the board kind. Both are optional text. */
export interface WorkSearch {
  sel?: string;
  kind?: string;
}

/** The route's `validateSearch`: a value that is not text is dropped, so a hand-edited address never breaks the page. */
export function parseWorkSearch(raw: Record<string, unknown>): WorkSearch {
  const text = (value: unknown) => (typeof value === "string" && value ? value : undefined);
  return { sel: text(raw.sel), kind: text(raw.kind) };
}

/**
 * The page's shared state, kept in the URL so a reload (or a pasted link) keeps it: the selected entity, which the attention list and
 * the board both highlight, and the board's kind. A change replaces the history entry and keeps the scroll.
 */
export function useWorkSearch() {
  const search = parseWorkSearch(useSearch({ strict: false }) as Record<string, unknown>);
  const navigate = useNavigate();
  const set = useCallback(
    (next: WorkSearch) => {
      void navigate({
        to: "/work",
        search: (prev) => parseWorkSearch({ ...prev, ...next }),
        replace: true,
        resetScroll: false,
      });
    },
    [navigate],
  );
  /** Select `ref`, or clear the selection when it already is. */
  const select = useCallback((ref: string) => set({ sel: search.sel === ref ? undefined : ref }), [set, search.sel]);
  return { sel: search.sel ?? null, kind: search.kind ?? null, select, setKind: (kind: string) => set({ kind }) };
}
