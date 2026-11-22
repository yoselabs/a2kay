// The triage queue (triage.js, ADR 0082): every kind whose ontology `ui.queue` hint says its items wait, drawn as age lanes of
// cards, oldest first. The ontology is the contract's real sample; the answers are `find` pages of a fictional vault shaped
// like contract/samples/graph_query.json. Ported from the former tests/ui/test_triage.py (its last test, the real ontology's open ask, is
// the first assertion over the sample ontology here; filing an answer is the backend's, tested there).
import { expect, test } from "vitest";
import { kindsOf } from "../model.js";
import * as m from "../triage.js";
import { sample } from "./contract.js";

const NOW = "2026-11-11";
const kinds = kindsOf(sample("ontology_ui"));

const harbor = "conversation/2026-10-06_10-00-00Z";
const berth = "conversation/2026-10-20_09-00-00Z";
const crane = "conversation/2026-11-09_15-00-00Z";
const TITLES = { [harbor]: "Harbor weekly", [berth]: "Berth review", [crane]: "Crane call" };
const item = (n, title, call, when, status, owner, due) => ({
  ref: `action_item/${n}`,
  title,
  when,
  derived_from: call,
  fields: { status, owed_by: owner, line_key: `key${n}`, ...(due ? { due } : {}) },
});

/** What `find` answers the action-item queue: the waiting (open) ones, oldest first; the done one is filtered out by the verb. */
const OPEN = [
  item(1, "Send the tide report", harbor, "2026-10-06T10:00:00Z", "open", "me", "2026-10-10"),
  item(2, "Chase the buoys", harbor, "2026-10-06T10:00:00Z", "open", "others"),
  item(4, "Review the berth plan", berth, "2026-10-20T09:00:00Z", "open", "me"),
  item(5, "Confirm the crane slot", crane, "2026-11-09T15:00:00Z", "open", "me", "2026-11-20"),
];

function queueOf(answers) {
  const asked = m.queues(kinds);
  const sources = asked.map((q) => ({ def: kinds.get(q.kind), page: answers[q.kind] ?? { items: [], total: 0 } }));
  return m.queue(sources, TITLES, NOW);
}
const queue = () => queueOf({ action_item: { items: OPEN, total: OPEN.length } });
const cards = (q) => Object.fromEntries(q.lanes.flatMap((l) => l.cards).map((c) => [c.title, c]));

const lanes = (q) =>
  q.lanes.map((lane) => [lane.title, lane.cards.map((c) => [c.title, c.origin.title, c.facts.map((f) => f.text).join(" | ")])]);

test("the queue is age lanes, oldest first, with each item its call and facts", () => {
  expect(lanes(queue())).toEqual([
    [
      "Waited over a month",
      [
        ["Send the tide report", "Harbor weekly", "me | overdue by 4 weeks | 5 weeks old"],
        ["Chase the buoys", "Harbor weekly", "others | 5 weeks old"],
      ],
    ],
    ["Two to four weeks", [["Review the berth plan", "Berth review", "me | 3 weeks old"]]],
    ["Under two weeks", [["Confirm the crane slot", "Crane call", "me | due next week | 2 days old"]]],
  ]);
});

test("a done item is not in the queue", () => {
  expect(Object.keys(cards(queue()))).not.toContain("Book the pilot boat");
});

test("the queue counts what it holds and how long the oldest has waited", () => {
  const q = queue();
  expect(q.counts).toEqual({ total: 4, overdue: 1, mine: 3, others: 1 });
  expect(q.oldest).toBe("5 weeks");
  expect(q.total).toBe(4);
});

test("an overdue card is marked late", () => {
  const c = cards(queue());
  expect(c["Send the tide report"].tone).toBe("late");
  expect("tone" in c["Chase the buoys"]).toBe(false);
});

test("a card carries the text an agent needs to review it", () => {
  const text = cards(queue())["Send the tide report"].copy;
  expect(text).toContain("Send the tide report");
  expect(text).toContain("Harbor weekly");
  expect(text).toContain("conversation/2026-10-06_10-00-00Z");
  expect(text).toContain("line_key:");
  expect(text).toContain("confirmed");
  expect(text).toContain("dismissed");
  expect(text).toContain("update");
  expect(text).toContain("review={line_key, decision}"); // the MCP verb an agent has; there is no MCP "review" verb
});

test("a card links to its call", () => {
  expect(cards(queue())["Review the berth plan"].to).toBe(berth);
});

test("a kind given a queue hint gets a question with no change to the UI", () => {
  const hint = { queue: { status: "state", waiting: "pending", owner: "pilot", due: "eta" } };
  const fixture = new Map(
    Object.entries({
      berth_request: {
        name: "berth_request",
        ui: hint,
        fields: [
          { name: "state", type: "string", classes: { pending: ["asked"] } },
          { name: "pilot", type: "string" },
          { name: "eta", type: "datetime" },
          { name: "notes", type: "string", many: true },
        ],
        time: [],
        summary: [],
      },
      person: { name: "person", fields: [], time: [], summary: [] },
    }),
  );
  expect(m.queues(fixture).map((q) => ({ kind: q.kind, query: q.query }))).toEqual([
    {
      kind: "berth_request",
      query: { type: "berth_request", where: { state: "@pending" }, fields: ["state", "pilot", "eta"], order: "when", limit: 200 },
    },
  ]);
});

test("an empty-test queue asks for every item and keeps those whose field is blank", () => {
  const ask = {
    name: "ask",
    ui: { queue: { empty: "answer" } },
    fields: [{ name: "answer", type: "string" }, { name: "on", type: "datetime" }],
    time: ["on"],
    summary: [],
  };
  const asked = m.queues(new Map([["ask", ask]])).map((q) => q.query);
  expect("where" in asked[0]).toBe(false);
  const items = [
    { ref: "ask/1", title: "Open", when: "2026-11-01T10:00:00Z", fields: {} },
    { ref: "ask/2", title: "Answered", when: "2026-11-02T10:00:00Z", fields: { answer: "yes" } },
  ];
  const q = m.queue([{ def: ask, page: { items, total: 2 } }], {}, NOW);
  expect(q.lanes.flatMap((l) => l.cards).map((c) => c.title)).toEqual(["Open"]);
  expect(q.total).toBe(1);
  expect(q.counts.others).toBe(0); // an ask has no owner field: it is not "waiting on others"
});

test("an open ask is in the queue of the real ontology until it is answered", () => {
  const open = { ref: "ask/1", title: "Was this one call?", when: "2026-11-09T15:00:00Z", fields: { asked_by: "housekeeping", on: "2026-11-09T15:00:00Z" } };
  const waiting = queueOf({ ask: { items: [open], total: 1 } });
  expect(waiting.lanes.flatMap((l) => l.cards).map((c) => c.title)).toEqual(["Was this one call?"]);
  const answered = { ...open, fields: { ...open.fields, answer: "yes" } };
  expect(queueOf({ ask: { items: [answered], total: 1 } }).lanes).toEqual([]);
});
