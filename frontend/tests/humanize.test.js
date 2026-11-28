// The UI's plain words for names, times and spans (humanize.js): `started_at` reads "Started", a timestamp reads
// "last month" with its UTC time on hover, 2520 seconds reads "42 min". Ported from the former tests/ui/test_humanize.py.
import { expect, test } from "vitest";
import * as humanize from "../humanize.js";

const m = { ...humanize };

const NOW = "2026-11-11T12:00:00Z";
// [function, ...arguments, expected] -> what it says; NOW stands for the clock argument.
const CASES = [
  [["ago", "2026-11-11T11:59:30Z", "@NOW"], "just now"],
  [["ago", "2026-11-11T11:30:00Z", "@NOW"], "30 min ago"],
  [["ago", "2026-11-11T08:00:00Z", "@NOW"], "4 h ago"],
  [["ago", "2026-11-11", "@NOW"], "today"],
  [["ago", "2026-11-10", "@NOW"], "yesterday"],
  [["ago", "2026-11-08", "@NOW"], "3 days ago"],
  [["ago", "2026-11-01", "@NOW"], "last week"],
  [["ago", "2026-10-20", "@NOW"], "3 weeks ago"],
  [["ago", "2026-10-06T10:00:00Z", "@NOW"], "last month"],
  [["ago", "2026-08-01", "@NOW"], "3 months ago"],
  [["ago", "2025-12-01", "@NOW"], "11 months ago"],
  [["ago", "2025-06-01", "@NOW"], "last year"],
  [["ago", "2023-11-11", "@NOW"], "3 years ago"],
  [["ago", "2026-11-12", "@NOW"], "tomorrow"],
  [["ago", "2026-11-15", "@NOW"], "in 4 days"],
  [["ago", "2026-11-20", "@NOW"], "next week"],
  [["ago", "2026-12-01", "@NOW"], "in 3 weeks"],
  [["ago", "2027-01-15", "@NOW"], "in 2 months"],
  [["utc", "2026-10-06T10:00:00Z"], "2026-10-06 10:00 UTC"],
  [["utc", "2026-10-06T10:00:00+02:00"], "2026-10-06 08:00 UTC"],
  [["utc", "2026-10-10"], "2026-10-10"],
  [["span", 1], "1 day"],
  [["span", 5], "5 days"],
  [["span", 14], "2 weeks"],
  [["span", 36], "5 weeks"],
  [["span", 75], "2 months"],
  [["span", 400], "1 year"],
  [["span", 800], "2 years"],
  [["duration", 45], "45 s"],
  [["duration", 2520], "42 min"],
  [["duration", 4200], "1 h 10 min"],
  [["duration", 7200], "2 h"],
  [["label", "started_at"], "Started at"],
  [["label", "started_at", {"type": "datetime"}], "Started"],
  [["label", "duration_sec", {"type": "int", "format": "duration"}], "Duration"],
  [["label", "owed_by"], "Owed by"],
  [["label", "people"], "People"],
  [["label", "line_key"], "Line key"],
  [["fieldView", "started_at", "2026-10-06T10:00:00Z", "@NOW", {"type": "datetime"}], {"label": "Started", "text": "last month", "title": "2026-10-06 10:00 UTC", "kind": "time", "value": "2026-10-06T10:00:00Z"}],
  [["fieldView", "seen", "2026-10-06T10:00:00Z", "@NOW"], {"label": "Seen", "text": "last month", "title": "2026-10-06 10:00 UTC", "kind": "time", "value": "2026-10-06T10:00:00Z"}],
  [["fieldView", "duration_sec", 2520, "@NOW", {"type": "int", "format": "duration"}], {"label": "Duration", "text": "42 min", "kind": "duration"}],
  [["fieldView", "wait_sec", 2520, "@NOW", {"type": "int"}], {"label": "Wait sec", "text": "2520", "kind": "text"}],
  [["fieldView", "medium", "call", "@NOW", {"type": "string"}], {"label": "Medium", "text": "call", "kind": "text"}],
  [["fieldView", "status", "dropped", "@NOW", {"type": "string", "classes": {"live": ["open"], "done": ["dropped"]}}], {"label": "Status", "text": "dropped", "kind": "chip", "tone": "done"}],
  [["fieldView", "status", "open", "@NOW", {"type": "string", "classes": {"live": ["open"], "done": ["dropped"]}}], {"label": "Status", "text": "open", "kind": "chip"}],
  [["fieldView", "people", [{"ref": "person/robin-vale", "title": "Robin Vale"}], "@NOW", {"type": "link", "many": true}], {"label": "People", "kind": "raw"}],
  [["isTimestamp", "2026-10-06T10:00:00Z"], true],
  [["isTimestamp", "2026-10-06"], true],
  [["isTimestamp", "call"], false],
  [["isTimestamp", "2026-10-06 and more"], false],
  [["parts", {"conversation": {"ref": "conversation/1", "title": "Call"}, "line_key": "abc", "quote": "- [ ] Draft"}], [{"label": "Conversation", "value": {"ref": "conversation/1", "title": "Call"}}, {"label": "Line key", "value": "abc"}, {"label": "Quote", "value": "- [ ] Draft"}]],
  [["parts", {"ref": "conversation/1", "title": "Call"}], null],
  [["parts", ["a", "b"]], null],
  [["tidy", "-10-16_16-33-09Z|10-16 peer review]] - and [[doc/a|Deck]] more"], "10-16 peer review - and [[doc/a|Deck]] more"],
  [["tidy", "see [[doc/contoso-portal|CMS & Portal Network Proposal (PD"], "see CMS & Portal Network Proposal (PD"],
  [["tidy", "tail of a/link]] after"], " after"],
  [["tidy", "see [[doc/a"], "see "],
  [["tidy", "whole [[doc/a|Deck]] stays"], "whole [[doc/a|Deck]] stays"],
  [["parts", "text"], null],
];

test.each(CASES.map(([call, expected]) => [call.join(" ").slice(0, 60), call, expected]))("it says it in plain words: %s", (_name, call, expected) => {
  const [fn, ...args] = call.map((a) => (a === "@NOW" ? NOW : a));
  expect(m[fn](...args)).toEqual(expected);
});
