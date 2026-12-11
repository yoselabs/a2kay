import { describeFeature, loadFeature } from "@amiceli/vitest-cucumber";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, vi } from "vitest";
import type { ActivityResult, PageRecentRow, ProblemsDigest } from "@/gen/types";
import { kindBucket } from "@/shared/lib/kind";
import { isoDay } from "@/shared/lib/time";
import { sample } from "../../contract";
import { Server } from "../../steps/server";
import { WorkData } from "../../steps/work-data";
import { freshBrowser, World } from "../../steps/world";

const feature = await loadFeature("tests/areas/overview/overview.feature"); // relative to frontend/, vitest's cwd

const text = (el: Element | null | undefined) => el?.textContent?.trim() ?? "";
const region = (name: string) => screen.findByRole("region", { name });
const tiles = () => [...document.querySelectorAll<HTMLElement>("[data-slot=kind-tile]")];
const tileOf = (kind: string) => {
  const tile = tiles().find((t) => text(t.querySelector("[data-slot=kind-name]")) === kind);
  if (!tile) throw new Error(`no tile for ${kind}`);
  return tile;
};
const squares = () => within(screen.getByRole("group", { name: "Activity, last 53 weeks" })).getAllByRole("button");
const squareOf = (day: string): HTMLElement => {
  const square = squares().find((s) => (s.getAttribute("aria-label") ?? "").startsWith(`${day}:`));
  if (!square) throw new Error(`no square for ${day}`);
  return square;
};
const hueOf = (el: Element) => [...el.classList].find((c) => /^k[0-7]$/.test(c));
const rowOf = (title: string) => {
  const link = within(screen.getByRole("table", { name: "Recent writes" })).getByRole("link", { name: title });
  return { link, row: link.closest("tr") as HTMLElement };
};
const problemOf = (label: string) => {
  const status = screen.getAllByText(label).find((el) => el.getAttribute("data-slot") === "status");
  if (!status) throw new Error(`no problem labelled ${label}`);
  return { status, value: status.closest("dt")?.nextElementSibling };
};

// Data the scenarios vary: always the contract sample with something changed, never a body written by hand.
const activity = sample("graph_activity") as ActivityResult;
const withQuietDays = (quiet: number): ActivityResult => {
  const days: Record<string, Record<string, number>> = { ...activity.days, "2026-01-16": { project: 30 } };
  for (let n = 0; n < quiet; n++) days[isoDay(new Date(2026, 0, 14 - n))] = { person: 1 };
  return { ...activity, days };
};
const recentRows = (held: number): PageRecentRow => {
  const base = (sample("graph_recent") as PageRecentRow).items ?? [];
  const items = Array.from({ length: held }, (_, n) => {
    const row = base[n % base.length] as NonNullable<PageRecentRow["items"]>[number];
    const copy = Math.floor(n / base.length) + 1;
    return copy === 1
      ? row
      : { ...row, ref: `${row.ref}-${copy}`, title: `${row.title} (${copy})`, change: "changed" as const };
  });
  return { items };
};
const digestWith = (warnings: number, broken: number): ProblemsDigest => {
  const digest = sample("admin_problems") as ProblemsDigest;
  return {
    ...digest,
    findings: { ...(digest.findings as NonNullable<ProblemsDigest["findings"]>), warn: warnings },
    broken_refs: { ...(digest.broken_refs as NonNullable<ProblemsDigest["broken_refs"]>), count: broken },
  };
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
  // An outline's phrases are written out in it (a shared `Step` does not match there), so these are plain functions.
  const tilesRead = (names: string) =>
    waitFor(() =>
      expect(tiles().map((t) => text(t.querySelector("[data-slot=kind-name]")))).toEqual(names.split(", ")),
    );
  const folded = (label: string) =>
    waitFor(() =>
      expect(text(within(document.querySelector("[data-slot=empty-kinds]") as HTMLElement).getByRole("button"))).toBe(
        label,
      ),
    );
  const litSquares = (n: number) => waitFor(() => expect(squares()).toHaveLength(n));
  const hue = (day: string, kind: string) => expect(hueOf(squareOf(day))).toBe(`k${kindBucket(kind)}`);
  const doctorUnread = () => expect(server.asked("graph_doctor")).toEqual([]);
  const shape = (label: string, wanted: string) =>
    waitFor(() => expect(problemOf(label).status.getAttribute("data-shape")).toBe(wanted));
  const noBanner = async () => {
    await shape("Broken links", "ok"); // the problems have loaded
    expect(document.querySelector("[data-slot=banner]")).toBeNull();
  };
  const reads = (label: string, wanted: string) => waitFor(() => expect(text(problemOf(label).value)).toBe(wanted));
  const heldRecent = (held: string) => {
    server.answerWith("graph_recent", (body) => {
      const limit = (body as { limit?: number } | undefined)?.limit;
      return { items: (recentRows(Number(held)).items ?? []).slice(0, limit) };
    });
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

  Scenario(
    "The kinds that hold entities are tiles, grouped as the ontology groups them, and empty kinds fold away",
    ({ When, Then, And }) => {
      When(`the owner opens the page "/ui/"`, () => open("/ui/"));
      Then(`the kind tiles read "decision, project, person"`, () => tilesRead("decision, project, person"));
      And(`the empty kinds are folded into "19 empty kinds"`, () => folded("19 empty kinds"));
    },
  );
  ScenarioOutline("A tile says what the kind holds and links to its list", ({ When, Then, And }, vars) => {
    When(`the owner opens the page "/ui/"`, () => open("/ui/"));
    Then(`the tile of "<kind>" says "<line>"`, () =>
      waitFor(() => {
        const tile = tileOf(vars.kind as string);
        expect(`${text(tile.querySelector("[data-slot=kind-count]"))} · ${text(tile.querySelector("small"))}`).toBe(
          vars.line,
        );
      }),
    );
    And(`the tile of "<kind>" links to "<href>"`, () => {
      expect(tileOf(vars.kind as string).getAttribute("href")).toBe(vars.href);
    });
  });

  Scenario("A day is lit in the hue of the kind written most that day", ({ When, Then, And }) => {
    When(`the owner opens the page "/ui/"`, () => open("/ui/"));
    Then("the pulse strip has {int} lit squares", (_ctx, n: number) => litSquares(n));
    And("the square for {string} has the hue of {string}", (_ctx, day: string, kind: string) => hue(day, kind));
  });
  ScenarioOutline("Busy days are marked high and the rest are not", ({ Given, When, Then, And }, vars) => {
    Given("the activity also holds <quiet> quiet days and one busy day", () => {
      server.answer("graph_activity", withQuietDays(Number(vars.quiet)));
    });
    When(`the owner opens the page "/ui/"`, () => open("/ui/"));
    Then("the pulse strip has <lit> lit squares", () => litSquares(Number(vars.lit)));
    And(`the square for "2026-01-16" has the hue of "project"`, () => hue("2026-01-16", "project"));
    And(`the square for "2026-01-16" is marked "high"`, () => {
      expect(squareOf("2026-01-16").dataset.level).toBe("high");
    });
    And(`the square for "2026-01-15" is marked "<mark>"`, () => {
      expect(squareOf("2026-01-15").dataset.level).toBe(vars.mark);
    });
  });
  ScenarioOutline("Pointing at a square reads that day's writes", ({ Given, When, And, Then }, vars) => {
    Given("the activity also holds 10 quiet days and one busy day", () => {
      server.answer("graph_activity", withQuietDays(10));
    });
    When(`the owner opens the page "/ui/"`, () => open("/ui/"));
    And(`the owner points at the square for "<day>"`, async () => {
      await litSquares(12);
      fireEvent.mouseEnter(squareOf(vars.day as string));
    });
    Then(`the strip reads "<text>"`, () =>
      waitFor(() => expect(text(document.querySelector("[data-slot=pulse-readout]"))).toBe(vars.text)),
    );
  });

  ScenarioOutline(
    "The recent table shows the newest ten at most, and no link to a list that does not exist yet",
    ({ Given, When, Then, And }, vars) => {
      Given("the server holds <held> recent writes", () => heldRecent(vars.held as string));
      When(`the owner opens the page "/ui/"`, () => open("/ui/"));
      Then("the recent table shows <shown> rows", () =>
        waitFor(() => {
          const table = screen.getByRole("table", { name: "Recent writes" });
          expect(table.querySelectorAll("tbody tr")).toHaveLength(Number(vars.shown));
        }),
      );
      And("the page asked for 10 recent writes", () => {
        expect(server.asked("graph_recent")[0]).toMatchObject({ limit: 10 });
      });
      And(`the page has no link "All recent"`, () => {
        expect(screen.queryByRole("link", { name: "All recent" })).toBeNull();
      });
    },
  );
  ScenarioOutline(
    "A recent row names its kind, says new or changed, and links to the entity",
    ({ Given, When, Then, And }, vars) => {
      Given("the server holds 12 recent writes", () => heldRecent("12"));
      When(`the owner opens the page "/ui/"`, () => open("/ui/"));
      Then(`the row "<title>" is marked "<change>"`, () =>
        waitFor(() =>
          expect(text(rowOf(vars.title as string).row.querySelector("[data-slot=change]"))).toBe(vars.change),
        ),
      );
      And(`the row "<title>" is of the kind "<kind>"`, () => {
        expect(text(rowOf(vars.title as string).row.querySelector("td:nth-child(2)"))).toBe(vars.kind);
      });
      And(`the row "<title>" links to "<href>"`, () => {
        expect(rowOf(vars.title as string).link.getAttribute("href")).toBe(vars.href);
      });
    },
  );

  Scenario(
    "A healthy vault shows its problems without a banner, and does not read the doctor",
    ({ When, Then, And }) => {
      When(`the owner opens the page "/ui/"`, () => open("/ui/"));
      Then("there is no problem banner", async () => {
        await shape("Broken links", "ok"); // the problems have loaded
        expect(document.querySelector("[data-slot=banner]")).toBeNull();
      });
      And(`the problem "Broken links" has the "ok" shape`, () => shape("Broken links", "ok"));
      And(`the problem "Data-quality findings" has the "idle" shape`, () => shape("Data-quality findings", "idle"));
      And(`the problem "Data-quality findings" reads "2 info"`, () => reads("Data-quality findings", "2 info"));
      And(`the problem "History: untracked" has the "idle" shape`, () => shape("History: untracked", "idle"));
      And(`the problem "Jobs, 10" reads "10 never run"`, () => reads("Jobs, 10", "10 never run"));
      And("the doctor has not been read", doctorUnread);
    },
  );
  ScenarioOutline(
    "A finding raises the banner, and the findings are read only when the owner opens them",
    ({ Given, When, Then, And }, vars) => {
      Given("the server reports <warnings> warnings and <broken> broken links", () => {
        server.answer("admin_problems", digestWith(Number(vars.warnings), Number(vars.broken)));
      });
      When(`the owner opens the page "/ui/"`, () => open("/ui/"));
      Then(`the problem banner says "<banner>"`, () =>
        waitFor(() => expect(text(document.querySelector("[data-slot=banner] [data-slot=status]"))).toBe(vars.banner)),
      );
      And(`the problem "Broken links" has the "<shape>" shape`, () => shape("Broken links", vars.shape as string));
      And(`the problem "Broken links" reads "<broken>"`, () => reads("Broken links", vars.broken as string));
      And("the doctor has not been read", doctorUnread);
      When("the owner opens the findings", async () => {
        const problems = await region("Problems");
        fireEvent.click(within(problems).getByRole("button", { expanded: false }));
      });
      Then("the findings list shows 2 rows", () =>
        waitFor(() => expect(document.querySelectorAll("[data-slot=finding]")).toHaveLength(2)),
      );
    },
  );

  ScenarioOutline(
    "A block that fails says so and can be retried, and the rest of the page stays",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server refuses "<verb>" once with "bad_request"`, () => {
        server.refuseOnce(vars.verb as string, "bad_request");
      });
      When(`the owner opens the page "/ui/"`, () => open("/ui/"));
      Then(`the page shows "<message>"`, () => shows(vars.message as string));
      And(`the page says "Overview"`, async () => {
        expect(await screen.findByRole("heading", { level: 1, name: "Overview" })).toBeTruthy();
      });
      And(`the kind tiles read "decision, project, person"`, () => tilesRead("decision, project, person"));
      And(`the empty kinds are folded into "19 empty kinds"`, () => folded("19 empty kinds"));
      When(`the owner presses Retry in the block "<block>"`, async () => {
        const block = await region(vars.block as string);
        fireEvent.click(within(block).getAllByRole("button", { name: "Retry" })[0] as HTMLElement);
      });
      Then(`the page does not show "<message>"`, () => waitFor(() => absent(vars.message as string)));
    },
  );
  Scenario("A locked vault shows one locked tile and keeps the problems", ({ Given, When, Then, And }) => {
    Given(`the server refuses "graph_recent" once with "vault_locked"`, () => {
      server.refuseOnce("graph_recent", "vault_locked");
    });
    When(`the owner opens the page "/ui/"`, () => open("/ui/"));
    Then(`the page shows "The vault is locked"`, () => shows("The vault is locked"));
    And(`the page does not show "Browse"`, () => absent("Browse"));
    And(`the problem "Broken links" has the "ok" shape`, () => shape("Broken links", "ok"));
  });

  ScenarioOutline("A block that waits shows a placeholder where it will be", ({ Given, When, Then }, vars) => {
    Given(`the server never answers "<verb>"`, () => {
      server.hang(vars.verb as string);
    });
    When(`the owner opens the page "/ui/"`, () => open("/ui/"));
    Then(`the block "<block>" shows a placeholder`, async () => {
      const block = await region(vars.block as string);
      expect(block.querySelector("[data-slot=skeleton]")).toBeTruthy();
    });
  });

  ScenarioOutline("An empty vault is one tile, while the problems stay", ({ Given, When, Then, And }, vars) => {
    Given("the vault holds <held> entities", () => {
      const info = { ...(sample("admin_instance_info") as object), node_count: Number(vars.held) };
      server.answer("admin_instance_info", info);
      if (Number(vars.held) === 0) {
        server.answer("graph_activity", { days: {}, kinds: {}, months: {} }).answer("graph_recent", { items: [] });
      }
    });
    When(`the owner opens the page "/ui/"`, () => open("/ui/"));
    Then(`the page shows "<shows>"`, () => shows(vars.shows as string));
    And(`the page does not show "<absent>"`, () => absent(vars.absent as string));
    And(`the problem "Broken links" has the "ok" shape`, () => shape("Broken links", "ok"));
    And("there is no problem banner", noBanner);
  });
  let work = new WorkData();
  const holdsWork = () => {
    work = new WorkData();
    work.install(server);
  };

  Scenario("The title line counts what waits in every queue and links to Work", ({ Given, When, Then, And }) => {
    Given("the server holds the work data", holdsWork);
    When(`the owner opens the page "/ui/"`, () => open("/ui/"));
    Then(`the page shows "6 things need your attention"`, () => shows("6 things need your attention"));
    And(`the attention link goes to "/ui/work"`, () =>
      waitFor(() =>
        expect(screen.getByRole("link", { name: "6 things need your attention" }).getAttribute("href")).toBe(
          "/ui/work",
        ),
      ),
    );
    And("the page asked for one waiting item of each queue", () =>
      waitFor(() => {
        const asked = (
          server.asked("graph_query") as { type: string; where: Record<string, unknown>; limit: number }[]
        ).filter((c) => c.limit === 1);
        expect(asked.map((c) => `${c.type}: ${JSON.stringify(c.where)}`).sort()).toEqual([
          'ask: {"answer":null}',
          'task: {"status":"@live"}',
        ]);
      }),
    );
  });

  ScenarioOutline(
    "The title line says nothing about attention when no queue holds an item",
    ({ Given, And, When, Then }, vars) => {
      Given("the server holds the work data", holdsWork);
      And(`the vault is set up as "<setup>"`, () => work.setUp(vars.setup as string));
      When(`the owner opens the page "/ui/"`, () => open("/ui/"));
      Then(`the page shows "entities"`, () => shows("entities"));
      And(`the page does not show "need your attention"`, async () => {
        // The counts are asked and answered before the line is judged: a count still in flight would leave the line bare for the wrong reason.
        await waitFor(() => expect(server.asked("graph_query")).toHaveLength(vars.setup === "no queue" ? 0 : 2));
        for (let n = 0; n < 3; n++) await new Promise((resolve) => setTimeout(resolve, 0));
        absent("need your attention");
      });
    },
  );
});
