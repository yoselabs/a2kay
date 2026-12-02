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

/** What the generated client says of the replies the UI reads (api.d.ts, from contract/openapi.json). */
type Schemas = import("./api").components["schemas"];
/** One row of a `find` page. */
export type Item = Schemas["EntityRow"];
export type Page = Schemas["FindPage"];
export type EntityLink = Schemas["LinkRow"];
export type Entity = Schemas["EntityRead"];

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

// The owner API's operations by verb name, read off the generated api.d.ts: a flat read is a GET, every other read a POST.
import type { paths } from "./api";

type Verbs<M extends "get" | "post"> = {
  [P in keyof paths]: P extends `/v1/${infer V}` ? (paths[P][M] extends object ? V : never) : never;
}[keyof paths];
type Op<V extends string, M extends "get" | "post"> = NonNullable<`/v1/${V}` extends keyof paths ? paths[`/v1/${V}`][M] : never>;
type Json<T> = T extends { content: { "application/json": infer J } } ? J : never;

export type GetVerb = Verbs<"get">;
export type PostVerb = Verbs<"post">;
export type Query<V extends GetVerb> = Op<V, "get"> extends { parameters: { query?: infer Q } } ? NonNullable<Q> : never;
export type Body<V extends PostVerb> = Op<V, "post"> extends { requestBody?: infer B } ? Json<NonNullable<B>> : never;
export type Reply<V extends string, M extends "get" | "post"> = Op<V, M> extends { responses: { 200: infer R } } ? Json<R> : never;
