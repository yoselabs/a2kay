// The routes of the page and the text helpers the pages share (route.js): which page a hash names, what the tab is called, how a
// person's badge reads, what a failed read says.
import { expect, test } from "vitest";
import { badgeOf, firstLine, messageOf, pathOf, personName, pluralOf, refOfUri, routeOf, titleOf } from "../route.js";

test.each([
  ["#/e/note/a%20b", "e/note/a b"],
  ["#e/note/x", "e/note/x"],
  ["#/", ""],
  ["", ""],
  ["#/search/50%25", "search/50%"],
])("the hash %s names the path %s", (hash, path) => {
  expect(pathOf(hash)).toBe(path);
});

test.each([
  ["e/note/a b", "entity", ["note/a b"]],
  ["triage", "triage", []],
  ["board/task", "board", ["task"]],
  ["queue/ask", "queue", ["ask"]],
  ["queue/ask/open", "queue", ["ask", "open"]],
  ["calendar", "calendar", [""]],
  ["calendar/2026-10", "calendar", ["2026-10"]],
  ["calendar/2026-10-06", "calendar", ["2026-10-06"]],
  ["map", "map", []],
  ["graph", "graph", []],
  ["recent", "recent", []],
  ["problems", "problems", []],
  ["kind/note", "kind", ["note"]],
  ["search/robin vale", "search", ["robin vale"]],
  ["", "home", []],
  ["/", "home", []],
  ["nowhere", "missing", ["nowhere"]],
  ["calendars", "missing", ["calendars"]],
  ["triage/extra", "missing", ["triage/extra"]],
])("the path %j is the %s page with %j", (path, page, args) => {
  expect(routeOf(path)).toEqual({ page, args });
});

test.each([
  ["triage", "Triage · A2K"],
  ["queue/ask/open", "Queue · A2K"],
  ["kind/note", "Kinds · A2K"],
  ["e/note/a b", "note/a b · A2K"],
  ["", "Browse · A2K"],
  ["nowhere", "Browse · A2K"],
])("the tab for %j is %s", (path, title) => {
  expect(titleOf(path)).toBe(title);
});

test("plural, ref and person names", () => {
  expect([pluralOf("note"), pluralOf("tasks")]).toEqual(["notes", "tasks"]);
  expect(refOfUri("kay://entity/note/a")).toBe("note/a");
  expect(refOfUri("note/a")).toBe("note/a");
  expect([personName("me"), personName("others"), personName("Robin Vale")]).toEqual(["Me", "Others", "Robin Vale"]);
});

test("a badge is two letters of the name and a colour slot that stays the same for the name", () => {
  expect(badgeOf("Robin Vale").initials).toBe("RV");
  expect(badgeOf("Robin Quinn Vale").initials).toBe("RV");
  expect(badgeOf("robin").initials).toBe("RO");
  expect(badgeOf("a").initials).toBe("A");
  expect(badgeOf("me")).toEqual({ initials: "ME", tone: "me" });
  expect(badgeOf("others")).toEqual({ initials: "+", tone: "others" });
  const tone = badgeOf("Robin Vale").tone;
  expect(Number(tone)).toBeGreaterThanOrEqual(0);
  expect(Number(tone)).toBeLessThan(6);
  expect(badgeOf("Robin Vale").tone).toBe(tone);
});

test("a failed read says its message, and keeps only the first line of the server's", () => {
  expect(messageOf(new Error("boom"))).toBe("boom");
  expect(messageOf("plain")).toBe("plain");
  expect(messageOf(undefined)).toBe("undefined");
  expect(firstLine(new Error("not_found: note/x; trace abc123"))).toBe("not_found: note/x");
  expect(firstLine("no semicolon")).toBe("no semicolon");
});
