// The work scenarios' data: the contract's ontology (which has a queue kind with a board, and a queue kind that waits on an empty field)
// and a small fictional set of rows behind a `find` that reads `type`, `where`, `order`, `counts`, `limit` and `cursor` the way the verb does.
import type { FindPage, UiKind, UiModel } from "@/gen/types";
import { sample } from "../contract";
import type { Server } from "./server";

type Fields = Record<string, unknown>;
export interface Item {
  ref: string;
  title: string;
  fields: Fields;
}

/** The names the server gives link values in `titles`: a ref -> title, for every ref a returned field holds. */
const NAMES: Record<string, string> = { "person/robin-vale": "Robin Vale" };

const task = (id: string, title: string, fields: Fields): Item => ({ ref: `task/${id}`, title, fields });
const ask = (id: string, title: string, on: string): Item => ({
  ref: `ask/${id}`,
  title,
  fields: { on, asked_by: "Robin Vale" },
});

/** Four tasks wait (one overdue on 2026-01-20), three are done, one dropped; two asks wait, one is answered. */
const tasks = (): Item[] => [
  task("send-acme", "Send Acme the revised schedule", {
    status: "open",
    due: "2026-01-18",
    owed_by: "Acme",
    urgency: "soon",
    firmness: "firm",
    due_approximate: "false",
    assignee: "person/robin-vale",
  }),
  task("confirm-pilot", "Confirm the pilot dates", { status: "doing", due: "2026-01-21", owed_by: "Fabrikam" }),
  task("draft-schedule", "Draft the Fabrikam schedule", { status: "proposed", owed_by: "Contoso" }),
  task("book-dry-run", "Book the dry run with Contoso", { status: "open", due: "2026-01-25", owed_by: "Contoso" }),
  task("share-plan", "Share the draft plan", { status: "done", due: "2026-01-05" }),
  task("sign-off", "Sign off the budget", { status: "done", due: "2026-01-03" }),
  task("close-books", "Close the books", { status: "done", due: "2026-01-02" }),
  task("second-pilot", "Run a second pilot", { status: "dropped", due: "2026-01-02" }),
];
const asks = (): Item[] => [
  ask("which-warehouse", "Which warehouse goes first?", "2026-01-17"),
  ask("second-manifest", "Does Contoso need a second manifest?", "2026-01-14"),
  {
    ...ask("settled", "Is the quay open?", "2026-01-10"),
    fields: { on: "2026-01-10", asked_by: "Robin Vale", answer: "Yes" },
  },
];

const ontology = () => sample("ontology_ui") as UiModel;
const kindOf = (model: UiModel, name: string) => model.kinds?.find((k) => k.name === name) as UiKind;

/** The kind with neither a queue nor a hint for its open class: only the order of its classes is left to say which is open. */
export const withoutQueue = (model: UiModel, name: string) => {
  const ui = { ...(kindOf(model, name).ui ?? {}) } as Record<string, unknown>;
  delete ui.queue;
  ui.options = { ...(ui.options as Record<string, unknown>), open: undefined };
  kindOf(model, name).ui = ui;
};
/** The kind says which class of its board field is open (`ui.options.open`). */
export const withOpenClass = (model: UiModel, name: string, cls: string) => {
  const ui = { ...(kindOf(model, name).ui ?? {}) } as Record<string, unknown>;
  ui.options = { ...(ui.options as Record<string, unknown>), open: cls };
  kindOf(model, name).ui = ui;
};
export const withClasses = (model: UiModel, name: string, order: string[]) => {
  const field = kindOf(model, name).fields?.find((f) => f.name === "status");
  const classes = field?.classes ?? {};
  if (field) field.classes = Object.fromEntries(order.map((c) => [c, classes[c] ?? []]));
};
/** More board kinds: copies of the first, under names of their own (`chore`, `errand`), up to `count` boards in all. */
export const withBoards = (model: UiModel, count: number) => {
  for (const name of EXTRA.slice(0, count - 1)) model.kinds?.push({ ...structuredClone(kindOf(model, "task")), name });
};
const withoutBoard = (model: UiModel) => {
  for (const kind of model.kinds ?? []) {
    const ui = { ...(kind.ui ?? {}) } as Record<string, unknown>;
    delete ui.options;
    kind.ui = ui;
  }
};
const withoutQueues = (model: UiModel) => {
  for (const kind of model.kinds ?? []) {
    const ui = { ...(kind.ui ?? {}) } as Record<string, unknown>;
    delete ui.queue;
    kind.ui = ui;
  }
};

const EXTRA = ["chore", "errand"];
const classOf = (model: UiModel, type: string, field: string, cls: string): string[] =>
  kindOf(model, type).fields?.find((f) => f.name === field)?.classes?.[cls] ?? [];

type Where = Record<string, unknown>;
const matches = (item: Item, where: Where, model: UiModel, type: string): boolean =>
  Object.entries(where).every(([key, want]) => {
    const op = /(<|>)$/.exec(key)?.[1];
    const field = key.replace(/[<>]$/, "");
    const have = item.fields[field];
    if (op === "<") return typeof have === "string" && have < String(want);
    if (want === null) return have === undefined || have === null || have === "";
    if (typeof want === "string" && want.startsWith("@"))
      return classOf(model, type, field, want.slice(1)).includes(String(have));
    return have === want;
  });

/**
 * The server's `find` over a few rows: filtered by `where` (a value, `@class`, `null`, `field<`), ordered by `when` (the due or `on`
 * field: `when` earliest first with the undated last, `-when` latest first), counted by `counts`, and paged by `limit` and `cursor`.
 */
function find(body: unknown, store: Record<string, Item[]>, model: UiModel): FindPage {
  const args = (body ?? {}) as {
    type?: string;
    where?: Where;
    order?: string;
    counts?: string[];
    limit?: number;
    cursor?: string;
    fields?: string[];
  };
  const type = args.type ?? "";
  const held = (store[type] ?? []).filter((item) => matches(item, args.where ?? {}, model, type));
  const when = (item: Item) => String(item.fields.due ?? item.fields.on ?? "");
  const sign = args.order === "-when" ? -1 : 1;
  const sorted = [...held].sort((a, b) => {
    if (!when(a) || !when(b)) return when(a) ? -1 : when(b) ? 1 : 0; // the undated last, either way round
    return sign * when(a).localeCompare(when(b));
  });
  const from = args.cursor ? Number(args.cursor) : 0;
  const limit = args.limit ?? 20;
  const items = sorted.slice(from, from + limit).map((item) => {
    const fields = Object.fromEntries(
      (args.fields ?? [])
        .filter((f) => item.fields[f] !== undefined)
        .map((f) => [f, item.fields[f] as string | string[]]),
    );
    const titles = Object.fromEntries(
      Object.values(fields)
        .flat()
        .filter((v) => NAMES[v])
        .map((v) => [v, NAMES[v] as string]),
    );
    return {
      ref: item.ref,
      title: item.title,
      when: when(item) || null,
      fields,
      ...(Object.keys(titles).length ? { titles } : {}),
    };
  });
  const counts = (args.counts ?? []).map((field) => {
    const tally = new Map<string, number>();
    for (const item of held) tally.set(String(item.fields[field]), (tally.get(String(item.fields[field])) ?? 0) + 1);
    return { field, values: [...tally].map(([value, count]) => ({ value, count })) };
  });
  const next = from + limit < held.length ? String(from + limit) : null;
  return { items, total: held.length, next_cursor: next, ...(counts.length ? { counts } : {}) };
}

/** What a scenario can set up besides the default work: the rows, the ontology, and what the server holds back. */
export class WorkData {
  store: Record<string, Item[]> = {
    task: tasks(),
    ask: asks(),
    ...Object.fromEntries(
      EXTRA.map((kind) => [kind, tasks().map((t) => ({ ...t, ref: t.ref.replace("task/", `${kind}/`) }))]),
    ),
  };
  model: UiModel = ontology();
  withheld: Record<string, number> = {};

  /** `n` more tasks that are open and undated, titled "Open task 1" .. "Open task n". */
  addOpenTasks(n: number): void {
    for (let i = 1; i <= n; i++)
      this.store.task?.push(task(`open-${i}`, `Open task ${i}`, { status: "open", owed_by: "Acme" }));
  }
  clearWaiting(): void {
    this.store.task = (this.store.task ?? []).filter((t) => ["done", "dropped"].includes(String(t.fields.status)));
    this.store.ask = (this.store.ask ?? []).filter((a) => a.fields.answer);
  }

  /** One of the three states a page has nothing to draw for: nothing waits, no kind declares a queue, no kind has a board. */
  setUp(setup: string): void {
    if (setup === "nothing waits") this.clearWaiting();
    if (setup === "no queue") withoutQueues(this.model);
    if (setup === "no board") withoutBoard(this.model);
  }

  install(server: Server): void {
    server.answer("ontology_ui", this.model);
    server.answerWith("graph_query", (body) => {
      const page = find(body, this.store, this.model);
      const type = (body as { type?: string } | undefined)?.type ?? "";
      return this.withheld[type] ? { ...page, withheld: this.withheld[type] } : page;
    });
  }
}
