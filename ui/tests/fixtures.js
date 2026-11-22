// Made-up graphs the graph, simulate and evolve tests share.
export const uri = (n) => `kay://entity/note/${n}`;

/** Two triangles of notes joined by one bridge, and one loose note: the shape a community finder must split on. */
export function twoClusters() {
  const ring = (names) => names.flatMap((a, i) => names.slice(i + 1).map((b) => [a, b]));
  const pairs = [...ring(["a1", "a2", "a3"]), ...ring(["b1", "b2", "b3"]), ["a1", "b1"]];
  return {
    nodes: ["a1", "a2", "a3", "b1", "b2", "b3", "lone"].map(uri),
    titles: {},
    truncated: false,
    edges: pairs.map(([a, b]) => ({ source_uri: uri(a), target_uri: uri(b), edge_type: "mention" })),
  };
}

