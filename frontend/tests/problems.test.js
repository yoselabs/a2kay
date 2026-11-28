// What is wrong, as plain sentences (problems.js): each function reads one reply of the owner API or /healthz and says what is
// off in it; an empty list when nothing is. The replies are made up here and obviously fictional.
import { expect, test } from "vitest";
import { doctorProblems, embedProblems, healthProblems, historyProblems, homeTrouble, infoCount, jobProblems, pendingProblems, serverProblems, validateProblems } from "../problems.js";

test("validation: each non-zero count is a sentence", () => {
  expect(validateProblems({ summary: { broken_refs: 3, bad_dates: 0, duplicate_ids: 1 } })).toEqual(["3 broken refs", "1 duplicate ids"]);
  expect(validateProblems({ summary: { broken_refs: 0 } })).toEqual([]);
  expect(validateProblems({})).toEqual([]);
});

test("doctor: findings above info are listed, info ones only counted", () => {
  const findings = [
    { severity: "warning", type: "note", reason: "no title" },
    { severity: "info", type: "note", reason: "long body" },
    { severity: "error", type: "call", reason: "no date" },
  ];
  expect(doctorProblems(findings)).toEqual(["note: no title", "call: no date"]);
  expect(infoCount(findings)).toBe(1);
  expect(doctorProblems([])).toEqual([]);
});

test("health: a false check and a format that differs are named, a missing check is not", () => {
  expect(healthProblems({ vault_writable: true, graph_db_present: true, vault_format: 4, code_format: 4 })).toEqual([]);
  expect(healthProblems({ vault_writable: false, config_readable: false, vault_format: 4, code_format: 4 })).toEqual(["vault_writable is false", "config_readable is false"]);
  expect(healthProblems({ vault_format: 3, code_format: 4 })).toEqual(["vault format 3 differs from code format 4"]);
});

test("history: a fine state is quiet, another state and unpushed commits are said", () => {
  for (const state of ["ok", "pending", "no_remote", "off", "untracked"]) expect(historyProblems({ history: { state } })).toEqual([]);
  expect(historyProblems({ history: { state: "diverged", unpushed: 2 } })).toEqual(["history is diverged", "2 commit(s) not pushed"]);
  expect(historyProblems({ history: { state: "ok", unpushed: 0 } })).toEqual([]);
  expect(historyProblems({})).toEqual(["history is undefined"]);
});

test("pending links, embeddings and jobs", () => {
  expect(pendingProblems({ items: [] })).toEqual([]);
  expect(pendingProblems({})).toEqual([]);
  expect(pendingProblems({ items: [1, 2] })).toEqual(["2 link(s) pending in the projection queue"]);
  expect(embedProblems({ search: { coverage: { pending: 0 } } })).toEqual([]);
  expect(embedProblems({})).toEqual([]);
  expect(embedProblems({ search: { coverage: { pending: 4 } } })).toEqual(["4 entity(ies) waiting to be embedded"]);
  expect(jobProblems("sweep", { found: true, status: "success" })).toEqual([]);
  expect(jobProblems("sweep", { found: false, status: "failed" })).toEqual([]);
  expect(jobProblems("sweep", { found: true, status: "failed" })).toEqual(["job sweep: failed"]);
  expect(jobProblems("sweep", { found: true, status: "failed", error: "disk full" })).toEqual(["job sweep: failed (disk full)"]);
});

test("server: not ready says the stage and message, a lock that is not ok is named", () => {
  expect(serverProblems({ ready: true, lock: { state: "ok" } })).toEqual([]);
  expect(serverProblems({ ready: false, stage: "loading", message: "warming up" })).toEqual(["not ready: loading warming up"]);
  expect(serverProblems({ ready: false, stage: "loading" })).toEqual(["not ready: loading "]);
  expect(serverProblems({ ready: true, lock: { state: "held" } })).toEqual(["lock is held"]);
});

test("home: a read that failed, a server not ready and embeddings waiting each count once", () => {
  expect(homeTrouble({ value: { ready: true } }, { value: {} })).toEqual([]);
  expect(homeTrouble({ error: "healthz: down" }, { error: "admin_health: down" })).toEqual(["could not read: healthz: down", "could not read: admin_health: down"]);
  expect(homeTrouble({ value: { ready: false, stage: "loading" } }, { value: {} })).toEqual(["not ready: loading"]);
  expect(homeTrouble({ value: { ready: true, search: { coverage: { pending: 3 } } } }, { value: {} })).toEqual(["3 waiting to be embedded"]);
  expect(homeTrouble({ value: {} }, { value: {} })).toEqual([]);
});
