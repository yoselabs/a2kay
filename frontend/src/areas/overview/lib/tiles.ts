import type { UiKind } from "@/gen/types";

export interface KindTile {
  name: string;
  group: string;
  shape: string;
  count: number;
  lastWrite: string | null;
}

export function kindTiles(
  kinds: UiKind[],
  counts: Record<string, number>,
  days: Record<string, Record<string, number>>,
): { tiles: KindTile[]; empty: string[] } {
  const browsable = kinds.filter((k): k is UiKind & { name: string } => Boolean(k.name) && k.storage !== "inline");
  const groups = [...new Set(browsable.map((k) => k.group ?? ""))];
  const dayKeys = Object.keys(days).sort();
  const lastWrite = (name: string) => [...dayKeys].reverse().find((day) => (days[day]?.[name] ?? 0) > 0) ?? null;
  const all = browsable
    .map((k) => ({
      name: k.name,
      group: k.group ?? "",
      shape: k.shape ?? "leaf",
      count: counts[k.name] ?? 0,
      lastWrite: lastWrite(k.name),
    }))
    .sort(
      (a, b) => groups.indexOf(a.group) - groups.indexOf(b.group) || b.count - a.count || a.name.localeCompare(b.name),
    );
  return { tiles: all.filter((t) => t.count > 0), empty: all.filter((t) => t.count === 0).map((t) => t.name) };
}
