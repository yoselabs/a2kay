import { describeFeature, loadFeature } from "@amiceli/vitest-cucumber";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, vi } from "vitest";
import type { FindPage } from "@/gen/types";
import { sample } from "../../contract";
import { Server } from "../../steps/server";
import { freshBrowser, World } from "../../steps/world";

const feature = await loadFeature("tests/areas/kind-list/kind-list.feature"); // relative to frontend/, vitest's cwd

const PAGE = 50;
const text = (el: Element | null | undefined) => el?.textContent?.trim() ?? "";
const table = () => screen.findByRole("table", { name: "Entities" });
const bodyRows = () => [...document.querySelectorAll<HTMLElement>("[data-slot=entity-row]")];
const rowOf = (title: string) => {
  const link = within(screen.getByRole("table", { name: "Entities" })).getByRole("link", { name: title });
  return { link, row: link.closest("tr") as HTMLElement };
};
const crumbs = () => within(screen.getByRole("navigation", { name: "Breadcrumb" }));

const rowsOf = (held: number) => {
  const base = (sample("graph_query") as FindPage).items ?? [];
  return Array.from({ length: held }, (_, n) => {
    const row = base[n % base.length] as NonNullable<FindPage["items"]>[number];
    return { ...row, ref: `${row.ref}-${n}`, title: `${row.title} ${n}` };
  });
};
/** The `graph_query` sample, grown to `held` rows and read by `limit` and `cursor` the way the verb reads them. */
const holding = (held: number) => (body: unknown) => {
  const { limit = PAGE, cursor } = (body ?? {}) as { limit?: number; cursor?: string };
  const from = cursor ? Number(cursor) : 0;
  const items = rowsOf(held).slice(from, from + limit);
  const next = from + limit < held ? String(from + limit) : null;
  return { items, total: held, next_cursor: next };
};

describeFeature(feature, ({ Background, Scenario, ScenarioOutline, AfterEachScenario }) => {
  const world = new World();
  let server = new Server();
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
  const columns = (names: string) =>
    waitFor(async () => {
      const heads = within(await table()).getAllByRole("columnheader");
      expect(heads.map(text)).toEqual(names.split(", "));
    });
  const listSays = (line: string) =>
    waitFor(() => expect(text(document.querySelector("[data-slot=list-count]"))).toBe(line));
  const links = (title: string, href: string) =>
    waitFor(() => expect(rowOf(title).link.getAttribute("href")).toBe(href));
  const loadsMore = async (times: number) => {
    for (let n = 1; n <= times; n++) {
      await waitFor(() => expect(bodyRows().length).toBeGreaterThan(0));
      fireEvent.click(await screen.findByRole("button", { name: "Load more" }));
      await waitFor(() => expect(server.asked("graph_query")).toHaveLength(n + 1));
    }
  };
  const holds = (held: number) => {
    server.answerWith("graph_query", holding(held));
  };
  const firstRead = () => server.asked("graph_query")[0] as Record<string, unknown>;
  const read = (pages: number) => waitFor(() => expect(server.asked("graph_query")).toHaveLength(pages));
  const stub = (flag: Record<string, unknown>) => {
    const row = { ref: "project/acme-rollout", fields: { status: "secret-status" }, ...flag };
    server.answer("graph_query", { items: [row], total: 1 });
  };
  const privateRow = () =>
    waitFor(() => {
      const row = bodyRows()[0] as HTMLElement;
      expect(text(row.querySelector("[data-slot=status]"))).toBe("private");
      expect(row.querySelector("a")).toBeNull();
      expect(text(row.querySelectorAll("td")[1])).toBe("");
    });
  const withheld = (n: number) => {
    server.answer("graph_query", { ...(sample("graph_query") as FindPage), withheld: n });
  };
  const retry = async () => {
    const block = await screen.findByRole("region", { name: "Entities" });
    fireEvent.click(within(block).getAllByRole("button", { name: "Retry" })[0] as HTMLElement);
  };
  const placeholder = async () => {
    const block = await screen.findByRole("region", { name: "Entities" });
    expect(block.querySelector("[data-slot=skeleton]")).toBeTruthy();
  };

  Background(({ Given, And }) => {
    Given("today is {string}", (_ctx, day: string) => {
      const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date(y, m - 1, d, 12));
    });
    And("the server answers from the contract samples", () => {
      server = new Server().install();
    });
  });

  ScenarioOutline(
    "The columns are the kind's summary fields, and the rows are its entities",
    ({ When, Then, And }, vars) => {
      When(`the owner opens the page "/ui/k/<kind>"`, () => open(`/ui/k/${vars.kind}`));
      Then(`the page says "<kind>"`, () => says(vars.kind as string));
      And(`the table columns read "<columns>"`, () => columns(vars.columns as string));
      And(`the list says "2 entities"`, () => listSays("2 entities"));
      And(`the table row "Acme Rollout" links to "/ui/e/project/acme-rollout"`, () =>
        links("Acme Rollout", "/ui/e/project/acme-rollout"),
      );
    },
  );

  ScenarioOutline(
    "A row wears the stamp of the kind its ref names, though the find sends no type",
    ({ When, Then }, vars) => {
      When(`the owner opens the page "/ui/k/<kind>"`, () => open(`/ui/k/${vars.kind}`));
      Then(`the table row "Acme Rollout" has the stamp "<stamp>"`, () =>
        waitFor(() => expect(text(rowOf("Acme Rollout").row.querySelector("[data-slot=stamp]"))).toBe(vars.stamp)),
      );
    },
  );

  Scenario("A row shows the values of the summary fields the find returned for it", ({ Given, When, Then }) => {
    Given(`the server returns each project row with the fields "status" as "active" and "horizon" as "2026-Q2"`, () => {
      const page = sample("graph_query") as FindPage;
      const items = (page.items ?? []).map((row) => ({
        ...row,
        fields: { status: "active", horizon: "2026-Q2" },
      }));
      server.answer("graph_query", { ...page, items });
    });
    When(`the owner opens the page "/ui/k/project"`, () => open("/ui/k/project"));
    Then(`the table row "Acme Rollout" shows "active, 2026-Q2" under the columns`, () =>
      waitFor(() => {
        const cells = [...rowOf("Acme Rollout").row.querySelectorAll("td")].slice(1, 3).map(text);
        expect(cells).toEqual(["active", "2026-Q2"]);
      }),
    );
  });

  ScenarioOutline("The page asks for the kind newest first, a page at a time", ({ When, Then }, vars) => {
    When(`the owner opens the page "/ui/k/<kind>"`, () => open(`/ui/k/${vars.kind}`));
    Then(`the page asked for the kind "<kind>" newest first, 50 at a time with "<fields>"`, () =>
      waitFor(() =>
        expect(firstRead()).toEqual({
          type: vars.kind,
          order: "-when",
          limit: PAGE,
          fields: (vars.fields as string).split(", "),
        }),
      ),
    );
  });

  ScenarioOutline("The breadcrumb leads back to the Overview", ({ When, Then, And }, vars) => {
    When(`the owner opens the page "/ui/k/<kind>"`, () => open(`/ui/k/${vars.kind}`));
    Then(`the breadcrumb reads "Overview / <kind>"`, () =>
      waitFor(() => {
        const items = crumbs().getAllByRole("listitem");
        expect(items.map(text).join(" / ")).toBe(`Overview / ${vars.kind}`);
      }),
    );
    And(`the breadcrumb links "Overview" to "/ui/"`, () => {
      expect(crumbs().getByRole("link", { name: "Overview" }).getAttribute("href")).toBe("/ui/");
    });
  });

  ScenarioOutline("Only the rows in view are drawn", ({ Given, When, Then, And }, vars) => {
    Given(`the server holds <held> entities of the kind "project"`, () => holds(Number(vars.held)));
    When(`the owner opens the page "/ui/k/project"`, () => open("/ui/k/project"));
    Then(`the list says "50 of <held> entities"`, () => listSays(`50 of ${vars.held} entities`));
    And("the table draws fewer than 50 rows", () => {
      expect(bodyRows().length).toBeGreaterThan(0);
      expect(bodyRows().length).toBeLessThan(PAGE);
    });
  });

  ScenarioOutline(
    "Loading more reads the next page by the cursor until the list is whole",
    ({ Given, When, And, Then }, vars) => {
      Given(`the server holds 120 entities of the kind "project"`, () => holds(120));
      When(`the owner opens the page "/ui/k/project"`, () => open("/ui/k/project"));
      And("the owner loads more <times> times", () => loadsMore(Number(vars.times)));
      Then(`the list says "<line>"`, () => listSays(vars.line as string));
      And("the page has read <asks> pages", () => read(Number(vars.asks)));
    },
  );

  Scenario("A kind that does not exist is not found", ({ When, Then, And }) => {
    When(`the owner opens the page "/ui/k/kind-zz"`, () => open("/ui/k/kind-zz"));
    Then(`the page says "Not found"`, () => says("Not found"));
    And(`the page shows "kind-zz"`, () => shows("kind-zz"));
  });

  ScenarioOutline("A kind with no entity says so", ({ Given, When, Then, And }, vars) => {
    Given(`the server holds 0 entities of the kind "<kind>"`, () => holds(0));
    When(`the owner opens the page "/ui/k/<kind>"`, () => open(`/ui/k/${vars.kind}`));
    Then(`the page shows "Nothing of this kind yet."`, () => shows("Nothing of this kind yet."));
    And(`the page does not show "entities"`, () => absent("entities"));
  });

  ScenarioOutline("Private entities are counted and never drawn", ({ Given, When, Then }, vars) => {
    Given("the server withheld <held> private entities", () => withheld(Number(vars.held)));
    When(`the owner opens the page "/ui/k/project"`, () => open("/ui/k/project"));
    Then(`the page shows "<line>"`, () => shows(vars.line as string));
  });

  ScenarioOutline("A private row shows a word and no field", ({ Given, When, Then, And }, vars) => {
    Given(`the server holds a private row marked "<mark>"`, () =>
      stub(vars.mark === "withheld" ? { withheld: true } : { sensitivity: "private" }),
    );
    When(`the owner opens the page "/ui/k/project"`, () => open("/ui/k/project"));
    Then("the table has a private row with no link and no field value", () => privateRow());
    And(`the page does not show "secret-status"`, () => absent("secret-status"));
  });

  ScenarioOutline("A block that fails says so and can be retried", ({ Given, When, Then, And }, vars) => {
    Given(`the server refuses "<verb>" once with "bad_request"`, () => {
      server.refuseOnce(vars.verb as string, "bad_request");
    });
    When(`the owner opens the page "/ui/k/project"`, () => open("/ui/k/project"));
    Then(`the page shows "Entities could not load"`, () => shows("Entities could not load"));
    When(`the owner presses Retry in the block "Entities"`, () => retry());
    Then(`the page does not show "Entities could not load"`, () => waitFor(() => absent("Entities could not load")));
    And(`the table row "Acme Rollout" links to "/ui/e/project/acme-rollout"`, () =>
      links("Acme Rollout", "/ui/e/project/acme-rollout"),
    );
  });

  ScenarioOutline("A block that waits shows a placeholder where it will be", ({ Given, When, Then }, vars) => {
    Given(`the server never answers "<verb>"`, () => {
      server.hang(vars.verb as string);
    });
    When(`the owner opens the page "/ui/k/project"`, () => open("/ui/k/project"));
    Then(`the block "Entities" shows a placeholder`, () => placeholder());
  });
});
