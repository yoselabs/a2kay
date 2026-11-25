// The entity page's related panels (panels.js, ADR 0078, a2kay-d824.2). The page asks one kind-shaped list of questions per
// entity and draws the answers as panels: `plan` writes the questions, `shape` turns an answer into rows. The ontology is
// the contract's real sample; the answers are `find` pages shaped like contract/samples/graph_query.json (what the verb
// returns is held by the backend's own contract check). Ported from the former tests/ui/test_panels.py.
import { expect, test } from "vitest";
import { kindsOf } from "../model.js";
import * as m from "../panels.js";
import { sample } from "./contract.js";

const NOW = "2026-11-11";
const CALL = "conversation/2026-10-06_10-00-00Z";
const kinds = kindsOf(sample("ontology_ui"));

const entity = (ref, fields = {}, links = []) => ({ ref, title: ref, fields, links });
const person = { ref: "person/robin-vale", title: "Robin Vale" };
const project = { ref: "project/7", title: "Harbor migration" };
const call = {
  ref: CALL,
  title: "Harbor weekly",
  when: "2026-10-06T10:00:00Z",
  fields: { started_at: "2026-10-06T10:00:00Z", medium: "call" },
};
const tide = {
  ref: "action_item/1",
  title: "Send the tide report",
  when: "2026-10-06T10:00:00Z",
  derived_from: CALL,
  fields: { status: "open", owed_by: "me", due: "2026-10-10" },
};
const boat = {
  ref: "action_item/2",
  title: "Book the pilot boat",
  when: "2026-10-06T10:00:00Z",
  derived_from: CALL,
  fields: { status: "done", owed_by: "others" },
};
// A task a job filed from the call: proposed until the owner decides, taken on with a reservation, its day a guess (ADR 0075).
const buoys = {
  ref: "task/43",
  title: "Chart the buoys",
  when: "2026-11-11T08:00:00Z",
  fields: { status: "proposed", urgency: "soon", due: "2026-11-14", firmness: "hedged", due_approximate: true },
};

/** What `find` answers each panel of the fictional vault: by the question's kind, or the panel's own key. */
const ANSWERS = {
  [`${CALL}`]: { action_item: [tide, boat], task: [buoys], linked_from: [tide, boat, buoys] },
  "person/robin-vale": { conversation: [call] },
  "project/7": { action_item: [tide, boat], conversation: [call], contains: [buoys] },
  "task/43": {},
};
const page = (items) => ({ items, total: items.length });

function answerOf(ref, panel) {
  if (!panel.query) return null;
  const key = panel.key === "contains" || panel.key === "linked_from" ? panel.key : panel.query.type;
  return page(ANSWERS[ref]?.[key] ?? []);
}

const facts = (row) => (row.facts ?? []).map((f) => f.text).join(" | ");

/** Every panel of `ent` as the page would draw it: title -> rows of [kind, title, sub, chip]. */
function panels(ent) {
  const plans = m.plan(ent, kinds);
  const out = {};
  for (const p of plans) {
    const shaped = m.shape(p, ent, answerOf(ent.ref, p), NOW);
    out[shaped.title] = shaped.rows
      .map((r) => [r.ref.split("/")[0], r.title, facts(r), r.chip ?? ""])
      .sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1));
  }
  return out;
}

const callEntity = entity(CALL, { people: [person], projects: [project] });

test("a call shows its action items, people, projects and the tasks filed from it", () => {
  const got = panels(callEntity);
  expect(got["Action items"]).toEqual([
    ["action_item", "Book the pilot boat", "others", "done"],
    ["action_item", "Send the tide report", "me | overdue by 4 weeks | 5 weeks old", "open"],
  ]);
  expect(got.People).toEqual([["person", "Robin Vale", "", ""]]);
  expect(got.Projects).toEqual([["project", "Harbor migration", "", ""]]);
  expect(got.Tasks).toEqual([["task", "Chart the buoys", "in 3 days | due approximate | soon | hedged", "proposed"]]);
  expect(got["Linked from"]).toEqual([
    ["action_item", "Book the pilot boat", "", "Action item"],
    ["action_item", "Send the tide report", "", "Action item"],
    ["task", "Chart the buoys", "", "Task"],
  ]);
  expect("Links" in got, "every link of a call is already in a panel of its own").toBe(false);
});

test("a person shows the calls and projects around them", () => {
  expect(panels(entity("person/robin-vale")).Conversations).toEqual([["conversation", "Harbor weekly", "last month | call", ""]]);
});

test("a project shows its action items, calls and what it contains", () => {
  const got = panels(entity("project/7"));
  expect(got["Action items"]).toEqual([
    ["action_item", "Book the pilot boat", "others", "done"],
    ["action_item", "Send the tide report", "me | overdue by 4 weeks | 5 weeks old", "open"],
  ]);
  expect(got.Conversations).toEqual([["conversation", "Harbor weekly", "last month | call", ""]]);
  expect(got.Contains).toEqual([["task", "Chart the buoys", "", "Task"]]);
});

test("a task shows the calls it came from, by derived_from", () => {
  const got = panels(entity("task/43", { derived_from: { ref: CALL, title: "Harbor weekly" } }));
  expect(got["Derived from"]).toEqual([["conversation", "Harbor weekly", "", ""]]);
});

test("a firm task with no guessed day shows no approximate flag", () => {
  const firm = { ...buoys, fields: { status: "open", firmness: "firm", due: "2026-11-14", due_approximate: false } };
  const panel = m.plan(callEntity, kinds).find((p) => p.title === "Tasks");
  const shaped = m.shape(panel, callEntity, page([firm]), NOW);
  expect(shaped.rows[0].facts.map((f) => f.text)).toEqual(["in 3 days", "firm"]);
});

test("an overdue open item is marked late", () => {
  const panel = m.plan(callEntity, kinds).find((p) => p.title === "Action items");
  const shaped = m.shape(panel, callEntity, answerOf(CALL, panel), NOW);
  expect(Object.fromEntries(shaped.rows.map((r) => [r.title, r.tone]))).toEqual({ "Send the tide report": "late", "Book the pilot boat": "done" });
});

const kind = (name, over = {}) => ({ name, storage: "file", shape: "leaf", time: [], summary: [], fields: [], incoming: [], ...over });

/** A kind the UI has never heard of, linking to `person`, with hints: the ontology alone says what a page shows. */
function fixtureKinds() {
  const link = { type: "link", link_to: ["person"], many: false };
  return new Map([
    ["person", kind("person", { incoming: [{ kind: "harbor_log", field: "pilot" }] })],
    [
      "harbor_log",
      kind("harbor_log", {
        fields: [{ name: "pilot", ...link }, { name: "depth", type: "int" }, { name: "tide", type: "string" }, { name: "berth", ...link }],
        ui: { hide: ["berth"], order: ["pilot"], together: [["depth", "tide"]] },
      }),
    ],
  ]);
}

test("a kind added to the ontology gets panels with no change to the UI", () => {
  const ks = fixtureKinds();
  const people = Object.fromEntries(m.plan({ ref: "person/robin-vale" }, ks).map((p) => [p.title, p]));
  expect(people["Harbor logs"].query.type).toBe("harbor_log");
  expect(people["Harbor logs"].query.backlinks_of).toBe("person/robin-vale");
  expect(m.plan({ ref: "harbor_log/1" }, ks).map((p) => p.title), "the berth panel is hidden by the kind's own hint").toEqual(["Pilot", "Linked from"]);
});

test("a kind is drawn without a definition with the links it has", () => {
  const plans = m.plan({ ref: "mystery/1", links: [{ dir: "out", edge: "ref", ref: "person/x", title: "X" }] }, new Map());
  expect(plans.map((p) => p.title)).toEqual(["Links", "Linked from"]);
});

test("fields follow the kind's order, hide and together hints", () => {
  const ent = { ref: "harbor_log/1", fields: { tide: "high", pilot: "person/x", depth: 4, berth: "person/y", note: "ok" } };
  const names = m.fieldLayout(ent, fixtureKinds()).map((b) => ("name" in b ? b.name : b.group.map((e) => e.name)));
  expect(names, "links go to their panels; the depth and tide fields are one block").toEqual([["tide", "depth"], "note"]);
});

test("a link whose target is gone is left out instead of breaking the panel", () => {
  const ent = {
    ref: "project/zephyr-launch",
    fields: {},
    links: [
      { dir: "out", edge: "owner", title: "Gone" },
      { dir: "out", ref: "person/robin-vale", title: "Robin Vale", edge: "owner" },
    ],
  };
  const shaped = m.shape({ title: "About", edge: "owner", row: "plain" }, ent, null, NOW);
  expect(shaped.rows.map((r) => r.ref)).toEqual(["person/robin-vale"]);
});
