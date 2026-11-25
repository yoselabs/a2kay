// The shapes the UI's modules pass between them (JSDoc imports them as `import("./types").Kind`). They describe what the
// owner API sends, read once through model.js; contract/ holds the wire's own schema. Types only: nothing runs.

export type Classes = Record<string, string[]>;
export type Fields = Record<string, any>;

export interface Field {
  name: string;
  type: string;
  many: boolean;
  required: boolean;
  format?: string;
  classes?: Classes;
  enum?: string[];
}

export interface Queue {
  status?: string;
  waiting?: string;
  owner?: string;
  due?: string;
  empty?: string;
}

export interface KindUi {
  queue?: Queue;
  hide?: string[];
  order?: string[];
  together?: string[][];
  options?: { board?: string };
}

export interface Kind {
  name: string;
  storage: string;
  group: string;
  shape?: string;
  parents: string[];
  children: string[];
  time: string[];
  summary: string[];
  fields: Field[];
  incoming: { kind: string }[];
  ui?: KindUi;
}
export type Kinds = Map<string, Kind>;

/** One row of a `find` page. */
export interface Item {
  ref: string;
  title: string;
  fields?: Fields;
  when?: string;
  derived_from?: string;
}
export interface Page {
  items?: Item[];
  total?: number;
}

export interface EntityLink {
  dir?: string;
  edge: string;
  ref?: string;
  title?: string;
}
export interface Entity {
  ref: string | null;
  fields?: Fields;
  links?: EntityLink[];
}

export interface Fact {
  icon: string;
  text: string;
  title?: string;
  tone?: string;
}
export interface Row {
  ref: string;
  to: string | null;
  title: string;
  facts: Fact[];
  chip: string;
  tone?: string;
}

export interface SpecField {
  name: string;
  type: string;
  format?: string;
  classes?: Classes;
  time: boolean;
}
export interface RowSpec {
  inline: boolean;
  status: { name: string; classes: Classes } | null;
  queue: Queue | null;
  summary: SpecField[];
}
export interface Panel {
  key: string;
  title: string;
  query?: Record<string, any>;
  edge?: string;
  edges?: string[];
  row: string;
  spec?: RowSpec;
}

export interface GNode {
  uri: string;
  ref: string;
  kind: string;
  title: string;
  degree: number;
  radius: number;
  center: boolean;
}
export interface GEdge {
  from: string;
  to: string;
  type: string;
}
export interface Graph {
  nodes: GNode[];
  edges: GEdge[];
  kinds: string[];
  edgeTypes: string[];
  truncated: boolean;
}
export type Point = [number, number];
export type Positions = Record<string, Point>;
export interface Size {
  width: number;
  height: number;
}
export interface Camera {
  k: number;
  x: number;
  y: number;
}

/** What the layouts read of a graph: a node's uri and whether it is the centre, an edge's two ends. */
export interface Layout {
  nodes: { uri: string; center: boolean; radius: number }[];
  edges: { from: string; to: string }[];
}
/** A box in the world: where a name, a count or a circle sits. */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface KMNode {
  uri: string;
  kind: string;
  title: string;
  count: number;
  self: number;
  degree: number;
  radius: number;
  center: boolean;
}
export interface KMEdge {
  from: string;
  to: string;
  count: number;
  type: string;
  width: number;
}
export interface KindMap {
  nodes: KMNode[];
  edges: KMEdge[];
}

export interface Hint {
  queue?: Queue;
}

/** A kind whose ontology says its items wait (`ui.queue`): what triage reads. */
export type QueuedKind = Kind & { ui: KindUi & { queue: Queue } };

/** Markdown as a tree: an element, or the string of a text node. */
export interface MdNode {
  tag: string;
  attrs: Record<string, string>;
  kids: (MdNode | string)[];
}
export interface TriageCard extends Row {
  kind: string;
  empty?: string;
  status?: string;
  itemRef?: string;
  origin: { ref: string; title: string } | null;
  fields: Fields;
  owner?: string;
  started?: string;
  days: number;
}

/** A node as the live layout holds it: d3 writes x, y and the pins (fx, fy); `held` and `fixed` are simulate.js's own. */
export interface SimNode {
  uri: string;
  x: number;
  y: number;
  radius: number;
  fx?: number | null;
  fy?: number | null;
  held?: boolean;
  fixed?: boolean;
}
