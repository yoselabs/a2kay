// The calendar (calendar.js, a2kay-d824.5): a month of days, each listing what happened that day, on each kind's own `time`
// field. The ontology is the contract's real sample; the answers are `find` pages of a fictional vault shaped like
// contract/samples/graph_query.json and the changes the rows of graph_recent. Ported from the former tests/ui/test_calendar.py.
import { expect, test } from "vitest";
import * as m from "../calendar.js";
import { kindsOf } from "../model.js";
import { sample } from "./contract.js";

const TODAY = "2026-10-12";
const kinds = kindsOf(sample("ontology_ui"));

const call = (id, title, started) => ({ ref: `conversation/${id}`, title, when: started, fields: { started_at: started } });
const action = (n, title, status, owner, started, due) => ({
  ref: `task/${n}`,
  title,
  when: started,
  derived_from: "conversation/2026-10-06_10-00-00Z",
  fields: { status, owed_by: owner, started_at: started, ...(due ? { due } : {}) },
});
/** What `find` answers each timed kind: the fictional vault's entities by the kind's own time field. */
const ANSWERS = {
  conversation: [
    call("2026-10-06_10-00-00Z", "Harbor weekly", "2026-10-06T10:00:00Z"),
    call("2026-10-20_09-00-00Z", "Berth review", "2026-10-20T09:00:00Z"),
    call("2026-09-30_09-00-00Z", "Quarter close", "2026-09-30T09:00:00Z"),
  ],
  task: [
    action(1, "Send the tide report", "open", "me", "2026-10-06T10:00:00Z", "2026-10-10"),
    action(2, "Book the pilot boat", "done", "others", "2026-10-06T10:00:00Z", "2026-10-06"),
    { ref: "task/43", title: "Chart the buoys", when: "2026-10-20T00:00:00Z", fields: { status: "open", due: "2026-10-20" } },
  ],
};
// The fixture writes its entities on one day: they are that day's changes.
const CHANGES = [
  { ref: "project/7", type: "project", title: "Harbor migration", change: "new", created: "2026-10-12T08:00:00Z", updated: "2026-10-12T08:00:00Z" },
];

function month(month, now = TODAY) {
  const asked = m.queries(kinds, month);
  const answers = asked.map((q) => ({ def: kinds.get(q.kind), field: q.field, page: { items: ANSWERS[q.kind] ?? [], total: (ANSWERS[q.kind] ?? []).length } }));
  return m.calendar(answers, CHANGES, month, TODAY, now);
}
const cells = (cal) => Object.fromEntries(cal.weeks.flat().map((d) => [d.date, d]));

test("a month is whole weeks, Monday first", () => {
  const cal = month("2026-10");
  expect(cal.title).toBe("October 2026");
  expect([cal.prev, cal.next]).toEqual(["2026-09", "2026-11"]);
  expect(cal.weeks.map((w) => w[0].date)).toEqual(["2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26"]);
  expect(cal.weeks.every((w) => w.length === 7)).toBe(true);
  const c = cells(cal);
  expect(c["2026-09-30"].inMonth).toBe(false);
  expect(c["2026-10-12"].today).toBe(true);
});

test("a day counts what happened on it by kind", () => {
  const c = cells(month("2026-10"));
  expect(c["2026-10-06"].kinds).toEqual([{ kind: "conversation", count: 1 }, { kind: "task", count: 1 }]);
  expect(c["2026-10-10"].kinds).toEqual([{ kind: "task", count: 1 }]);
  expect(c["2026-10-20"].kinds).toEqual([{ kind: "conversation", count: 1 }, { kind: "task", count: 1 }]);
  expect(c["2026-10-07"].kinds).toEqual([]);
});

test("a day lists its calls, the tasks they produced and what changed", () => {
  const day = month("2026-10").days["2026-10-06"];
  const rows = Object.fromEntries(day.groups.map((g) => [g.kind, g.rows.map((r) => [r.title, r.chip]).sort()]));
  expect(rows).toEqual({
    conversation: [["Harbor weekly", ""]],
    task: [["Book the pilot boat", "done"]],
  });
});

test("a day outside the month is left out", () => {
  const cal = month("2026-10");
  expect("2026-09-30" in cal.days, "the lead-in days of the grid belong to the month before").toBe(false);
  expect(month("2026-09").days["2026-09-30"].groups[0].rows[0].title).toBe("Quarter close");
});

test("what was written that day is listed as changed", () => {
  const written = Object.values(month("2026-10").days).flatMap((d) => d.changes.map((c) => [c.title, c.change]));
  expect(written).toContainEqual(["Harbor migration", "new"]);
});

test("a time earlier today reads as past, not future", () => {
  // The page's clock is a moment, not a date: a call at 10:00 seen at 20:00 the same day happened hours ago.
  const day = month("2026-10", "2026-10-06T20:00:00Z").days["2026-10-06"];
  const group = day.groups.find((g) => g.kind === "conversation");
  const said = group.rows[0].facts.map((f) => f.text);
  expect(said.some((t) => t.includes("ago")), said.join()).toBe(true);
  expect(said.some((t) => t.startsWith("in ")), said.join()).toBe(false);
});
