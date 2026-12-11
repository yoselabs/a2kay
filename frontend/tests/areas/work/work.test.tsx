import { describeFeature, loadFeature } from "@amiceli/vitest-cucumber";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, vi } from "vitest";
import { Server } from "../../steps/server";
import { WorkData, withBoards, withClasses, withOpenClass, withoutQueue } from "../../steps/work-data";
import { freshBrowser, World } from "../../steps/world";

const feature = await loadFeature("tests/areas/work/work.feature"); // relative to frontend/, vitest's cwd

const text = (el: Element | null | undefined) => el?.textContent?.trim() ?? "";
const all = (selector: string, root: ParentNode = document) => [...root.querySelectorAll<HTMLElement>(selector)];
const region = (name: string) => screen.findByRole("region", { name });
const regionNow = (name: string) => screen.getByRole("region", { name });
const queue = (kind: string) => regionNow(`${kind} queue`);
const lane = (value: string) => regionNow(`${value} lane`);
const lanes = () => all("[data-slot=lane]");
const laneName = (el: HTMLElement) => (el.getAttribute("aria-label") ?? "").replace(/ lane$/, "");
const cards = (root: HTMLElement) => all("[data-slot=work-card]", root);
const PLACES: Record<string, string> = { "attention list": "Needs attention", board: "Board" };
const where = (w: unknown) =>
  Object.entries((w ?? {}) as Record<string, unknown>)
    .map(([k, v]) => (k.endsWith("<") ? `${k}${v}` : `${k}=${v}`))
    .join(", ");
type Body = {
  type?: string;
  where?: Record<string, unknown>;
  order?: string;
  counts?: string[];
  limit?: number;
  fields?: string[];
};

describeFeature(feature, ({ Background, Scenario, ScenarioOutline, AfterEachScenario }) => {
  const world = new World();
  let server = new Server();
  let data = new WorkData();
  freshBrowser();
  AfterEachScenario(() => {
    world.close();
    freshBrowser();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });
  const open = (path: string) => world.open(path);
  const shows = (snippet: string) => waitFor(() => expect(document.body.textContent).toContain(snippet));
  const absent = (snippet: string) => expect(document.body.textContent).not.toContain(snippet);
  const says = (heading: string) =>
    waitFor(() => expect(text(screen.getByRole("heading", { level: 1 }))).toBe(heading));
  const calls = () => server.asked("graph_query") as Body[];
  const queueRow = (title: string) =>
    waitFor(() => {
      const link = within(regionNow("Needs attention")).getByRole("link", { name: title });
      return link.closest("tr") as HTMLElement;
    });
  const cardOf = (title: string) =>
    waitFor(() => within(regionNow("Board")).getByRole("link", { name: title }).closest("li") as HTMLElement);
  const selectorIn = (place: string, title: string) =>
    within(regionNow(PLACES[place] as string)).getByRole("button", { name: `Select ${title}` });
  const selectedIn = async (title: string) => {
    for (const place of Object.keys(PLACES)) {
      await waitFor(() => expect(selectorIn(place, title).getAttribute("aria-pressed")).toBe("true"));
    }
  };
  const pressMore = async (name: string, times: number) => {
    for (let n = 0; n < times; n++) {
      const before = cards(lane(name)).length;
      await waitFor(() => expect(within(lane(name)).getByRole("button", { name: "More" })).toBeTruthy());
      fireEvent.click(within(lane(name)).getByRole("button", { name: "More" }));
      await waitFor(() => expect(cards(lane(name)).length).toBeGreaterThan(before));
    }
  };
  const placeholder = async (name: string) => {
    const block = await region(name);
    expect(block.querySelector("[data-slot=skeleton]")).toBeTruthy();
  };
  const laneTotal = (name: string) => text(lane(name).querySelector("h3 span"));
  const laneIs = (name: string, state: string, total: string) =>
    waitFor(() => {
      expect(lane(name).getAttribute("data-open")).toBe(state === "open" ? "true" : "false");
      expect(laneTotal(name)).toBe(total);
    });
  const refuseFind = (block: string, code: string) => {
    const [type, kindOfBlock] = block.split(" ") as [string, string];
    server.refuseWhen("graph_query", code, (body) => {
      const b = body as Body;
      return kindOfBlock === "queue"
        ? b.type === type && b.order === "when"
        : b.type === "task" && b.where?.status === type;
    });
  };
  const holdsContent = (name: string) =>
    waitFor(() =>
      expect(all("[data-slot=queue-row], [data-slot=work-card]", regionNow(name)).length).toBeGreaterThan(0),
    );
  const retry = async (name: string) => {
    fireEvent.click(within(await region(name)).getAllByRole("button", { name: "Retry" })[0] as HTMLElement);
  };
  const switcher = () => screen.queryByRole("tablist", { name: "Kind" });
  const sets = () => new URLSearchParams(window.location.search);

  Background(({ Given, And }) => {
    Given("today is {string}", (_ctx, day: string) => {
      const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date(y, m - 1, d, 12));
    });
    And("the server answers from the contract samples", () => {
      server = new Server().install();
    });
    And("the server holds the work data", () => {
      data = new WorkData();
      data.install(server);
    });
  });

  Scenario("The page says it is read only", ({ When, Then, And }) => {
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the page says "Work"`, () => says("Work"));
    And(`the page shows "Read only. Nothing here can be dragged or filed"`, () =>
      shows("Read only. Nothing here can be dragged or filed"),
    );
  });

  ScenarioOutline("A queue lists what waits, earliest first and the undated last", ({ When, Then }, vars) => {
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the queue "<kind>" lists "<titles>"`, () =>
      waitFor(() =>
        expect(
          within(queue(vars.kind as string))
            .getAllByRole("link")
            .map(text),
        ).toEqual((vars.titles as string).split(", ")),
      ),
    );
  });

  ScenarioOutline(
    "A row says its state as a shape, who it waits on, and when it is due",
    ({ When, Then, And }, vars) => {
      When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
      Then(`the queue row "<title>" reads "<cells>"`, async () => {
        const row = await queueRow(vars.title as string);
        expect(all("td", row).slice(1).map(text).join(", ")).toBe(vars.cells);
      });
      And(`the queue row "<title>" has the "<shape>" shape`, async () => {
        const row = await queueRow(vars.title as string);
        expect(row.querySelector("[data-slot=status]")?.getAttribute("data-shape")).toBe(vars.shape);
      });
    },
  );

  Scenario("A queue that waits on an empty field says how long each item has waited", ({ When, Then }) => {
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the queue row "Which warehouse goes first?" reads "waiting 3 days ago"`, async () => {
      const row = await queueRow("Which warehouse goes first?");
      expect(all("td", row).slice(1).map(text).join(", ")).toBe("waiting 3 days ago");
    });
  });

  ScenarioOutline("The counts come from the server, not from the rows shown", ({ When, Then }, vars) => {
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the count "<count>" reads "<figure>"`, () =>
      waitFor(() => {
        const tile = all("[data-slot=count]").find((t) => text(t.querySelector("span")) === vars.count);
        expect(text(tile?.querySelector("b"))).toBe(vars.figure);
      }),
    );
  });

  ScenarioOutline(
    "The page asks each queue for what waits, with the fields the ontology names",
    ({ When, Then, And }, vars) => {
      When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
      Then(`the page asked for the queue "<kind>" with "<where>" and the fields "<fields>"`, () =>
        waitFor(() => {
          const call = calls().find((c) => c.type === vars.kind && c.order === "when" && !c.counts);
          expect(call && where(call.where)).toBe(vars.where);
          expect(call?.fields?.join(", ")).toBe(vars.fields);
          expect(call?.limit).toBe(20);
        }),
      );
      And("the page asked for one waiting item of each queue", () =>
        waitFor(() => {
          const ones = calls().filter((c) => c.limit === 1 && !c.counts && !where(c.where).includes("<"));
          expect(ones.map((c) => `${c.type}: ${where(c.where)}`).sort()).toEqual([
            "ask: answer=null",
            "task: status=@live",
          ]);
        }),
      );
    },
  );

  ScenarioOutline(
    "Overdue is counted by the server against today, only for a queue with a due field",
    ({ When, Then }, vars) => {
      When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
      Then(`the page asked how many "<kind>" items are overdue with "<where>"`, () =>
        waitFor(() => {
          const asked = calls().filter((c) => c.type === vars.kind && where(c.where).includes("<"));
          expect(asked.map((c) => where(c.where)).join("; ") || "none").toBe(vars.where);
        }),
      );
    },
  );

  Scenario("The board has a lane for each value, in the order the kind lists them", ({ When, Then }) => {
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the board lanes read "proposed, open, doing, done, dropped"`, () =>
      waitFor(() => expect(lanes().map(laneName).join(", ")).toBe("proposed, open, doing, done, dropped")),
    );
  });

  ScenarioOutline("A lane is open or folded by its class, and shows its exact total", ({ When, Then }, vars) => {
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the lane "<lane>" is <state> and counts <total>`, () =>
      laneIs(vars.lane as string, vars.state as string, vars.total as string),
    );
  });

  Scenario("A folded lane shows its latest two cards until the owner asks for more", ({ When, Then }) => {
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the lane "done" shows 2 of 3 cards`, () =>
      waitFor(() => {
        expect(cards(lane("done"))).toHaveLength(2);
        expect(laneTotal("done")).toBe("3");
      }),
    );
    When(`the owner presses More in the lane "done"`, () => pressMore("done", 1));
    Then(`the lane "done" shows 3 of 3 cards`, () =>
      waitFor(() => {
        expect(cards(lane("done"))).toHaveLength(3);
        expect(laneTotal("done")).toBe("3");
      }),
    );
  });

  ScenarioOutline("A lane pages by the cursor, twenty cards at a time", ({ Given, When, And, Then }, vars) => {
    Given("the vault holds <extra> more open tasks", () => data.addOpenTasks(Number(vars.extra)));
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    And(`the owner presses More in the lane "open" <times> times`, async () => {
      await waitFor(() => expect(cards(lane("open"))).toHaveLength(20));
      await pressMore("open", Number(vars.times));
    });
    Then(`the lane "open" shows <shown> of <held> cards`, () =>
      waitFor(() => {
        expect(cards(lane("open"))).toHaveLength(Number(vars.shown));
        expect(laneTotal("open")).toBe(String(vars.held));
      }),
    );
    And(`the page asked for the lane "open" with 20 cards a page`, () => {
      const asked = calls().filter((c) => c.type === "task" && c.where?.status === "open");
      expect(asked.length).toBeGreaterThan(0);
      expect(asked.every((c) => c.limit === 20 && c.order === "-when")).toBe(true);
    });
  });

  ScenarioOutline("A card is a link with a meta line made from the ontology", ({ When, Then, And }, vars) => {
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the card "<title>" links to "<href>"`, async () => {
      const card = await cardOf(vars.title as string);
      expect(within(card).getAllByRole("link")[0]?.getAttribute("href")).toBe(vars.href);
    });
    And(`the card "<title>" reads "<meta>"`, async () => {
      const card = await cardOf(vars.title as string);
      expect(all("[data-slot=card-meta] > span", card).map(text).join(", ")).toBe(vars.meta);
    });
  });

  ScenarioOutline(
    "A kind with a board and neither a queue nor an open hint opens the first class listed",
    ({ Given, And, When, Then }, vars) => {
      Given(`the ontology gives "task" no queue and no open hint`, () => withoutQueue(data.model, "task"));
      And(`the ontology lists the classes of "task" as "<classes>"`, () =>
        withClasses(data.model, "task", (vars.classes as string).split(", ")),
      );
      When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
      Then(`the board lanes read "proposed, open, doing, done, dropped"`, () =>
        waitFor(() => expect(lanes().map(laneName).join(", ")).toBe("proposed, open, doing, done, dropped")),
      );
      And(`the lane "<open>" is open and counts <total>`, () =>
        laneIs(vars.open as string, "open", vars.total as string),
      );
      And(`the lane "<folded>" is folded and counts <ftotal>`, () =>
        laneIs(vars.folded as string, "folded", vars.ftotal as string),
      );
    },
  );

  ScenarioOutline(
    "A kind that says which class is open opens on it, whatever the order of its classes",
    ({ Given, And, When, Then }, vars) => {
      Given(`the ontology lists the classes of "task" as "<classes>"`, () =>
        withClasses(data.model, "task", (vars.classes as string).split(", ")),
      );
      And(`the ontology says "task" opens on the class "<open class>"`, () =>
        withOpenClass(data.model, "task", vars["open class"] as string),
      );
      When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
      Then(`the lane "<open>" is open and counts <total>`, () =>
        laneIs(vars.open as string, "open", vars.total as string),
      );
      And(`the lane "<folded>" is folded and counts <ftotal>`, () =>
        laneIs(vars.folded as string, "folded", vars.ftotal as string),
      );
    },
  );

  ScenarioOutline(
    "More than one board kind makes a switcher, and the choice is kept in the address",
    ({ Given, When, Then }, vars) => {
      Given("the ontology holds <boards> board kinds", () => withBoards(data.model, Number(vars.boards)));
      When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
      Then(`the kind switcher reads "<tabs>"`, () =>
        waitFor(() => {
          const tabs = switcher()
            ? within(switcher() as HTMLElement)
                .getAllByRole("tab")
                .map(text)
            : [];
          expect(tabs.join(", ") || "none").toBe(vars.tabs);
        }),
      );
    },
  );

  const shownKind = (kind: string) =>
    waitFor(() => {
      const hrefs = cards(regionNow("Board")).map((card) => card.querySelector("a")?.getAttribute("href") ?? "");
      expect(hrefs.length).toBeGreaterThan(0);
      expect(hrefs.every((h) => h.startsWith(`/ui/e/${kind}/`))).toBe(true);
    });

  ScenarioOutline("Picking a kind swaps the board and the address keeps it", ({ Given, When, And, Then }, vars) => {
    Given("the ontology holds 3 board kinds", () => withBoards(data.model, 3));
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    And(`the owner picks the kind "<kind>" in the switcher`, async () => {
      const tab = await within(await screen.findByRole("tablist", { name: "Kind" })).findByRole("tab", {
        name: vars.kind as string,
      });
      fireEvent.mouseDown(tab, { button: 0, ctrlKey: false });
    });
    Then(`the board shows cards of "<kind>"`, () => shownKind(vars.kind as string));
    And(`the address holds the kind "<kind>"`, () => waitFor(() => expect(sets().get("kind")).toBe(vars.kind)));
  });

  ScenarioOutline("A reload keeps the kind the owner picked", ({ Given, When, Then }, vars) => {
    Given("the ontology holds 3 board kinds", () => withBoards(data.model, 3));
    When(`the owner opens the page "/ui/work?kind=<kind>"`, () => open(`/ui/work?kind=${vars.kind}`));
    Then(`the board shows cards of "<kind>"`, () => shownKind(vars.kind as string));
  });

  ScenarioOutline(
    "Selecting an entity highlights it in the attention list and in the board, and the address keeps it",
    ({ When, And, Then }, vars) => {
      When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
      And(`the owner selects "<title>" in the "<place>"`, async () => {
        await waitFor(() => expect(selectorIn(vars.place as string, vars.title as string)).toBeTruthy());
        fireEvent.click(selectorIn(vars.place as string, vars.title as string));
      });
      Then(`"<title>" is selected in the attention list and in the board`, () => selectedIn(vars.title as string));
      And(`the address holds the selection "<ref>"`, () => waitFor(() => expect(sets().get("sel")).toBe(vars.ref)));
    },
  );

  ScenarioOutline("A reload keeps the selection", ({ When, Then }, vars) => {
    When(`the owner opens the page "/ui/work?sel=<ref>"`, () => open(`/ui/work?sel=${vars.ref}`));
    Then(`"<title>" is selected in the attention list and in the board`, () => selectedIn(vars.title as string));
  });

  ScenarioOutline("Selecting the selected entity again clears the selection", ({ When, And, Then }, vars) => {
    When(`the owner opens the page "/ui/work?sel=task/send-acme"`, () => open("/ui/work?sel=task/send-acme"));
    And(`the owner clears the selection of "Send Acme the revised schedule" in the "<place>"`, async () => {
      await selectedIn("Send Acme the revised schedule");
      fireEvent.click(selectorIn(vars.place as string, "Send Acme the revised schedule"));
    });
    Then("nothing is selected", () =>
      waitFor(() => expect(all("[data-slot=select-toggle][aria-pressed=true]")).toHaveLength(0)),
    );
    And("the address holds no selection", () => expect(sets().has("sel")).toBe(false));
  });

  ScenarioOutline("A section with nothing to draw says why", ({ Given, When, Then }, vars) => {
    Given(`the vault is set up as "<setup>"`, () => data.setUp(vars.setup as string));
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the page shows "<line>"`, () => shows(vars.line as string));
  });

  ScenarioOutline("Private items are counted under their queue and never drawn", ({ Given, When, Then }, vars) => {
    Given(`the queue "<kind>" withheld <held> private items`, () => {
      data.withheld[vars.kind as string] = Number(vars.held);
    });
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the page shows "<line>"`, () => shows(vars.line as string));
  });

  ScenarioOutline("A block that waits shows a placeholder where it will be", ({ Given, When, Then }, vars) => {
    Given(`the server never answers "graph_query"`, () => {
      server.hang("graph_query");
    });
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the block "<block>" shows a placeholder`, () => placeholder(vars.block as string));
  });

  ScenarioOutline(
    "A block that fails says so, leaves the others alone, and can be retried",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server refuses the find of "<block>" once with "bad_request"`, () =>
        refuseFind(vars.block as string, "bad_request"),
      );
      When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
      Then(`the page shows "<block> could not load"`, () => shows(`${vars.block} could not load`));
      And(`the block "<other>" holds a card or a row`, () => holdsContent(vars.other as string));
      When(`the owner presses Retry in the block "<block>"`, () => retry(vars.block as string));
      Then(`the page does not show "<block> could not load"`, () =>
        waitFor(() => absent(`${vars.block} could not load`)),
      );
    },
  );

  Scenario("A locked vault says so in place of the page", ({ Given, When, Then }) => {
    Given(`the server refuses "ontology_ui" once with "vault_locked"`, () => {
      server.refuseOnce("ontology_ui", "vault_locked");
    });
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the page shows "The vault is locked"`, () => shows("The vault is locked"));
  });

  Scenario("A locked queue says so inside its block, with no retry", ({ Given, When, Then, And }) => {
    Given(`the server refuses the find of "task queue" once with "vault_locked"`, () =>
      refuseFind("task queue", "vault_locked"),
    );
    When(`the owner opens the page "/ui/work"`, () => open("/ui/work"));
    Then(`the page shows "The vault is locked"`, () => shows("The vault is locked"));
    And(`the block "ask queue" holds a card or a row`, () => holdsContent("ask queue"));
  });
});
