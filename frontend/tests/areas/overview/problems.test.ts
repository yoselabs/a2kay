import { expect, it } from "vitest";
import { pipelineRows, serverRows, severityShape, troubled, vaultRows } from "@/areas/overview/lib/problems";
import type { HealthResult, ProblemsDigest } from "@/gen/types.gen";
import { sample } from "../../contract";

const digest = sample("admin_problems") as ProblemsDigest;
const health = sample("admin_health") as HealthResult;
const shapes = (rows: { shape: string }[]) => rows.map((r) => r.shape);

it("the sample vault is healthy: notes and jobs that never ran are not problems", () => {
  const rows = [...vaultRows(health, digest), ...serverRows(health), ...pipelineRows(digest)];
  expect(troubled(rows)).toEqual([]);
  expect(vaultRows(health, digest).map((r) => [r.label, r.shape, r.value])).toEqual([
    ["Vault writable, stores present", "ok", "ok"],
    ["Data-quality findings", "idle", "2 info"],
    ["Broken links", "ok", "0"],
  ]);
});

it.each([
  [{ block: 1, warn: 2, info: 0 }, "bad", "1 block, 2 warn"],
  [{ block: 0, warn: 2, info: 3 }, "warn", "2 warn, 3 info"],
  [{ block: 0, warn: 0, info: 0 }, "ok", "none"],
])("findings %j read as %s", (findings, shape, value) => {
  const row = vaultRows(health, { ...digest, findings: { ...findings, checked_at: "x" } })[1];
  expect([row?.shape, row?.value, row?.expand]).toEqual([shape, value, shape === "ok" ? undefined : "findings"]);
});

it("a broken link is a problem, and so is a vault that cannot be written", () => {
  const rows = vaultRows(
    { ...health, vault_writable: false, graph_db_present: false },
    {
      ...digest,
      broken_refs: { count: 4, checked_at: "x" },
    },
  );
  expect(shapes(rows)).toEqual(["bad", "idle", "bad"]);
  expect(rows[0]?.value).toBe("vault not writable, graph db missing");
  expect(rows[2]?.value).toBe("4");
});

it.each([
  ["ok", "ok"],
  ["pending", "warn"],
  ["offline", "warn"],
  ["conflict", "bad"],
  ["auth", "bad"],
  ["untracked", "idle"],
  ["something-new", "idle"],
])("history state %s is %s", (state, shape) => {
  expect(severityShape(state)).toBe(shape);
  expect(serverRows({ ...health, history: { ...health.history, state } })[0]?.shape).toBe(shape);
});

it("the server tile lists what the owner must act on: alerts, conflicts, the last error, a refused push", () => {
  const rows = serverRows({
    ...health,
    history: {
      state: "conflict",
      tracked: true,
      remote: true,
      push_access: false,
      unpushed: 3,
      alerts: ["push refused"],
      conflicted: ["a.md", "b.md"],
      last_error: "boom",
    },
  });
  expect(rows.map((r) => [r.label, r.shape, r.value])).toEqual([
    ["History: conflict", "bad", "3 unpushed"],
    ["push refused", "bad", "alert"],
    ["Conflicted files", "bad", "2"],
    ["Last error", "warn", "boom"],
    ["Remote sync", "warn", "no push access"],
  ]);
  expect(serverRows({ ...health, history: undefined })).toEqual([
    { key: "history", shape: "idle", label: "History", value: "not reported" },
  ]);
  expect(serverRows(health).map((r) => [r.label, r.value])).toEqual([
    ["History: untracked", "not tracked"],
    ["Remote sync", "not configured"],
  ]);
});

it("the pipeline tile counts jobs by their last run, the projection queue and the embeddings", () => {
  expect(pipelineRows(digest).map((r) => [r.label, r.shape, r.value])).toEqual([
    ["Jobs, 10", "ok", "10 never run"],
    ["Projection queue", "ok", "empty"],
    ["Embeddings", "idle", "nothing to index"],
  ]);
  const rows = pipelineRows({
    ...digest,
    jobs: { states: { success: 2, failed: 1, "timed-out": 1, invalid: 1 }, checked_at: "x" },
    pending: { count: 6, checked_at: "x" },
    embedding: { total: 10, embedded: 4, pending: 5, skipped: 1, percent: 40, checked_at: "x" },
  });
  expect(rows.map((r) => [r.shape, r.value])).toEqual([
    ["bad", "3 failed or invalid"],
    ["warn", "6 waiting"],
    ["warn", "40% indexed"],
  ]);
});

it("a digest that holds nothing yields no rows", () => {
  expect(pipelineRows({})).toEqual([]);
  expect(vaultRows(health, {}).map((r) => r.label)).toEqual(["Vault writable, stores present"]);
});
