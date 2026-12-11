/** A kind's colour bucket, 0..7 (class `k0`..`k7`): FNV-1a over its id, mod 8. The id is data; no kind is named in the frontend
 * (ADR 0082). Two kinds may share a bucket: the name is always printed beside the colour. */
export function kindBucket(kind: string): number {
  let h = 2166136261;
  for (const c of kind) {
    h ^= c.charCodeAt(0);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0) % 8;
}

/**
 * The kind a `find` row is of: its `type`, else the part of its `ref` before the slash. The wire sends no `type` on a plain row
 * and the validated reader fills it with "", so absence here is "empty", not `undefined`.
 */
export function rowKind(row: { ref: string; type?: string | null }): string {
  return row.type || row.ref.split("/")[0] || "";
}

/** The two letters on a kind's stamp: the first letters of a hyphenated name, else the first two letters. */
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

/** A row the server held back: it says so (`withheld`) or is a stub (`sensitivity` with no title). Nothing else about it is drawn. */
export function isWithheld(row: { withheld?: boolean | null; sensitivity?: unknown; title?: string | null }): boolean {
  return Boolean(row.withheld) || Boolean(row.sensitivity && !row.title);
}
