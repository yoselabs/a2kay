// What the Entity page's scenarios read: named entities built over the contract's own `entity_read` sample, and a `find` that
// answers the way the verb does (by `backlinks_of`/`edge`/`type`, by `parent`, by `limit` and `cursor`). Fictional names only.
import { sample } from "../contract";

type Json = Record<string, unknown>;
const base = sample("entity_read") as Json;
const meta = { created: "2026-01-15T09:30:00Z", updated: "2026-01-18T11:02:00Z", version: "0a1b2c3d" };
const person = (n: number, title: string) => ({ ref: `person/owner-${n}`, title });
const robin = { ref: "person/robin-vale", title: "Robin Vale" };
const programme = { ref: "project/acme-programme", title: "Acme Programme" };
const mention = (text: string, ref: string | null, title?: string, extra: Json = {}) => ({
  dir: "out",
  edge: "mention",
  text,
  ref,
  ...(title ? { title } : {}),
  ...extra,
});

/** The entities a scenario can ask the server to read, by name. Each is an `entity_read` reply. */
export const FIXTURES: Record<string, Json> = {
  ancestors: { ...base, ancestors: [programme] },
  meeting: {
    ref: "conversation/weekly-sync",
    title: "Weekly sync with Acme",
    fields: {
      medium: "call",
      started_at: "2026-01-15T09:30:00Z",
      ended_at: "2026-01-15T10:22:00Z",
      duration_sec: 3120,
      time_approximate: false,
      participants: ["acme", "fabrikam"],
      projects: [{ ref: "project/acme-rollout", title: "Acme Rollout" }],
      attributions: [{ who: "hidden by the ontology" }],
      trust: "low",
      extra: { first: "1", second: "2" },
      sensitivity: "restricted",
      people: [],
    },
    meta,
  },
  task: {
    ref: "task/draft-the-schedule",
    title: "Draft the schedule",
    fields: {
      status: "doing",
      urgency: "today",
      due: "2026-01-21",
      assignee: robin,
      owed_to: [1, 2, 3, 4, 5].map((n) => person(n, `Owner ${n}`)),
      owed_by: "Robin Vale",
      sources: [{ ref: "conversation/weekly-sync", title: "Weekly sync with Acme" }],
      sensitivity: "private",
    },
    meta,
  },
  decision: {
    ref: "decision/use-one-manifest",
    title: "Use one manifest",
    fields: { status: "accepted", date: "2026-01-15", decided_by: robin },
    meta,
  },
  person: { ref: "person/robin-vale", title: "Robin Vale", fields: {}, meta },
  restricted: {
    ...base,
    title: "Quiet note",
    sensitivity: "restricted",
    meta: { ...meta, effective_trust: "low" },
  },
  letter: {
    ref: "project/acme-rollout",
    title: "Acme Rollout",
    ancestors: [programme],
    fields: {
      status: "scoping",
      horizon: "bounded",
      part_of: programme,
      stakeholders: [{ name: "a" }, { name: "b" }, { name: "c" }],
      tags: ["warehouse", "q1"],
    },
    body: [
      "Move the Acme warehouse. The owner is [[person/robin-vale|Robin]], who agreed with [[person/robin-vale]] again.",
      "Contoso asked for a dry run: [[Contoso]]. A ghost: [[person/ghost]]. Hidden: [[person/ada-quill]].",
      "This is part of [[project/acme-programme]].",
      "Nothing is linked in this one.",
    ].join("\n\n"),
    links: [
      mention("person/robin-vale|Robin", "person/robin-vale", "Robin Vale"),
      mention("person/robin-vale", "person/robin-vale", "Robin Vale"),
      mention("Contoso", "org/contoso", "Contoso"),
      mention("person/ghost", null),
      mention("person/ada-quill", "person/ada-quill", undefined, { sensitivity: "private" }),
    ],
    links_cut: 3,
    meta: { ...meta, attachments: [{ name: "notes.txt", size: 12, media_type: "text/plain" }] },
  },
  cut: {
    ref: "project/acme-rollout",
    title: "Acme Rollout",
    body: "The lead of a long text.\n",
    meta: { ...meta, truncated: true },
    outline: [
      { heading: "Plan", level: 1, id: "plan", chars: 100 },
      { heading: "Risks", level: 2, id: "risks", chars: 50 },
    ],
  },
  "cut-flat": {
    ref: "project/acme-rollout",
    title: "Acme Rollout",
    body: "The lead of a long text.\n",
    meta: { ...meta, truncated: true },
  },
  bare: { ref: "project/acme-rollout", title: "Acme Rollout", fields: { status: "scoping" }, meta },
};

type Body = { backlinks_of?: string; parent?: string; type?: string; edge?: string; limit?: number; cursor?: string };
const page = (all: Json[], body: Body, extra: Json = {}) => {
  const from = body.cursor ? Number(body.cursor) : 0;
  const size = body.limit ?? 20;
  return {
    items: all.slice(from, from + size),
    total: all.length,
    next_cursor: from + size < all.length ? String(from + size) : null,
    ...extra,
  };
};

/** The entities inside a container: a decision, a task, then more of each; the page also counts them by kind. */
function inside(held: number, body: Body) {
  const rows = Array.from({ length: held }, (_, n): Json => {
    const decision = n % 2 === 0;
    const title = n === 0 ? "Use one manifest" : n === 1 ? "Draft the schedule" : `Item ${n}`;
    return {
      ref: `${decision ? "decision" : "task"}/item-${n}`,
      title,
      type: decision ? "decision" : "task",
      when: "2026-01-19T08:00:00Z",
      fields: decision ? { date: "2026-01-19", status: "accepted" } : { due: "2026-01-21" },
    };
  });
  const decisions = Math.ceil(held / 2);
  const counts = [
    {
      field: "type",
      values: [
        { value: "decision", count: decisions },
        { value: "task", count: held - decisions },
      ],
    },
  ];
  return page(rows, body, { counts });
}

/** A `find` of what the server holds: entities inside the container, and entities that link in, by `<kind>.<field>` or `mention`. */
export function holding(state: { inside: number; links: Record<string, number> }) {
  return (raw: unknown) => {
    const body = (raw ?? {}) as Body;
    if (body.parent) return inside(state.inside, body);
    const key = body.edge === "mention" ? "mention" : `${body.type}.${body.edge}`;
    const kind = body.type ?? "note";
    const rows = Array.from(
      { length: state.links[key] ?? 0 },
      (_, n): Json => ({
        ref: `${kind}/${key.replace(".", "-")}-${n}`,
        title: `${kind} ${n + 1}`,
        type: kind,
        when: "2026-01-19T08:00:00Z",
      }),
    );
    return page(rows, body);
  };
}
