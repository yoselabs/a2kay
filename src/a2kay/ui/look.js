// How a kind looks wherever it is named (ADR 0082): derived from the kind's name and shape, never from a table, so a
// kind the UI has never seen is drawn like any other and keeps its look between loads. `tone` names a `.tone-*` class.

const TONES = ["sky", "violet", "emerald", "amber", "rose", "slate"];

// A plugin's `plugin.kind` is styled by its kind name.
const nameOf = (kind) => String(kind).split(".").pop();

// FNV-1a: small, stable, and it spreads short names.
function hash(text) {
  let h = 2166136261;
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  return h;
}

/** The icon and tone of a kind: its letter (a container gets a folder mark instead) on a tone from its name. */
export function look(kind, shape) {
  const name = nameOf(kind);
  return { icon: shape === "container" ? "🗂️" : (name[0] || "?").toUpperCase(), tone: TONES[hash(name) % TONES.length] };
}
