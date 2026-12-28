export function kindBucket(kind: string): number {
  let h = 2_166_136_261;
  for (const c of kind) {
    h ^= c.charCodeAt(0);
    h = Math.imul(h, 16_777_619);
  }
  return (h >>> 0) % 8;
}

export function rowKind(row: { ref: string; type?: string | null }): string {
  return row.type || row.ref.split("/")[0] || "";
}

export function stampLetters(kind: string): string {
  const parts = kind.split(/[-_\s]+/).filter(Boolean);
  const raw =
    parts.length > 1
      ? parts
          .map((part) => part.slice(0, 1))
          .join("")
          .slice(0, 2)
      : kind.slice(0, 2);
  return raw ? raw.slice(0, 1).toUpperCase() + raw.slice(1).toLowerCase() : "?";
}

export function isWithheld(row: { withheld?: boolean | null; sensitivity?: unknown; title?: string | null }): boolean {
  return Boolean(row.withheld) || Boolean(row.sensitivity && !row.title);
}

export function titledFields(row: {
  fields?: Record<string, unknown> | null;
  titles?: Record<string, string> | null;
}): Record<string, unknown> {
  const titles = row.titles ?? {};
  const named = (value: unknown): unknown =>
    typeof value === "string" && titles[value] ? { ref: value, title: titles[value] } : value;
  return Object.fromEntries(
    Object.entries(row.fields ?? {}).map(([name, value]) => [
      name,
      Array.isArray(value) ? value.map(named) : named(value),
    ]),
  );
}
