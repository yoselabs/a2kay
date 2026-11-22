// How a kind looks wherever it is named (ADR 0082): derived from the kind's name and shape, never from a table, so a
// kind the UI has never seen is drawn like any other and keeps its look between loads. `tone` names a `.tone-*` class.

const TONES = ["sky", "violet", "emerald", "amber", "rose", "slate"];

// A plugin's `plugin.kind` is styled by its kind name.
/**
 * @param {string} kind
 * @returns {string}
 */
const nameOf = (kind) => /** @type {string} */ (String(kind).split(".").pop());

// FNV-1a: small, stable, and it spreads short names.
/**
 * @param {string} text
 * @returns {number}
 */
function hash(text) {
  let h = 2166136261;
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  return h;
}

/**
 * The icon and tone of a kind: its letter on a tone from its name.
 *
 * @param {string} kind
 * @param {unknown} _shape
 * @returns {{ icon: string, tone: string }}
 */
export function look(kind, _shape) {
  const name = nameOf(kind);
  return { icon: (name[0] || "?").toUpperCase(), tone: /** @type {string} */ (TONES[hash(name) % TONES.length]) };
}
