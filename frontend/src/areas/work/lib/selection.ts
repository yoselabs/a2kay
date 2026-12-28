import { useNavigate, useSearch } from "@tanstack/react-router";
import { useCallback } from "react";

export interface WorkSearch {
  sel?: string;
  kind?: string;
}

export function parseWorkSearch(raw: Record<string, unknown>): WorkSearch {
  const text = (value: unknown) => (typeof value === "string" && value ? value : undefined);
  return { sel: text(raw.sel), kind: text(raw.kind) };
}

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
  const select = useCallback((ref: string) => set({ sel: search.sel === ref ? undefined : ref }), [set, search.sel]);
  return { sel: search.sel ?? null, kind: search.kind ?? null, select, setKind: (kind: string) => set({ kind }) };
}
