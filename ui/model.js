// The ontology model as the owner API sends it. The reply is lean, as for an agent: an empty list or map is left out, so a
// kind with no children or no summary arrives without those keys. Read it once here, so every reader below can count on a list.

const LISTS = ["parents", "children", "time", "summary", "fields", "incoming"];

/**
 * One kind with every list present, its storage and group named, and each field's `many` and `required` spelled out.
 *
 * @param {Record<string, any>} raw
 * @returns {import("./types").Kind}
 */
export function kindOf(raw) {
  /** @type {Record<string, any>} */
  const kind = { storage: "file", group: "", ...raw };
  for (const key of LISTS) kind[key] = raw[key] || [];
  kind.fields = kind.fields.map((/** @type {Record<string, any>} */ f) => ({ many: false, required: false, ...f }));
  return /** @type {import("./types").Kind} */ (kind);
}

/**
 * The kinds of an `ontology_ui` reply by name; a reply with no kinds is no kinds.
 *
 * @param {{ kinds?: Record<string, any>[] } | null | undefined} reply
 * @returns {import("./types").Kinds}
 */
export const kindsOf = (reply) => new Map(((reply && reply.kinds) || []).map((raw) => [raw.name, kindOf(raw)]));
