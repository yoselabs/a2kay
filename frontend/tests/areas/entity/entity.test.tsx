import { describeFeature, loadFeature } from "@amiceli/vitest-cucumber";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, vi } from "vitest";
import type { UiModel } from "@/gen/types";
import { sample } from "../../contract";
import { FIXTURES, holding } from "../../steps/entity";
import { Server } from "../../steps/server";
import { freshBrowser, World } from "../../steps/world";

const feature = await loadFeature("tests/areas/entity/entity.feature"); // relative to frontend/, vitest's cwd

const text = (el: Element | null | undefined) => el?.textContent?.trim() ?? "";
const all = (selector: string, root: ParentNode = document) => [...root.querySelectorAll<HTMLElement>(selector)];
const one = (selector: string, root: ParentNode = document) => root.querySelector<HTMLElement>(selector);
const crumbs = () => within(screen.getByRole("navigation", { name: "Breadcrumb" }));
const panel = () => one("[data-slot=field-list][aria-label=Fields]") as HTMLElement;
const panelValue = (label: string) => {
  const term = rowLabels().find((dt) => text(dt) === label);
  return term?.nextElementSibling as HTMLElement;
};
const rowLabels = () => [...panel().children].filter((el) => el.tagName === "DT") as HTMLElement[];
const paragraph = (n: number) => all("[data-slot=par]")[n - 1] as HTMLElement;
const glosses = (n: number) => all("[data-slot=gloss]", paragraph(n));
const glossName = (gloss: Element) => {
  const name = text(gloss.querySelector("a, [data-slot=status]"));
  const why = text(gloss.querySelector("small"));
  return why ? `${name}: ${why}` : name;
};
const incoming = () => one("section[aria-labelledby=h-in]") as HTMLElement;
const outgoing = () => one("section[aria-labelledby=h-out]") as HTMLElement;
const groupIn = (heading: string) => all("[data-slot=link-group]", incoming()).find((g) => g.dataset.group === heading);
const groupOut = (key: string) => all("[data-slot=link-group]", outgoing()).find((g) => g.dataset.group === key);
const titles = (group: HTMLElement | undefined) => all("li a", group).map(text).join(", ");
const contents = () => one("section[aria-label=Contents], section[aria-label=Contains]") as HTMLElement;
const childRows = () => all("[data-slot=child-row]");

describeFeature(feature, ({ Background, Scenario, ScenarioOutline, AfterEachScenario }) => {
  const world = new World();
  let server = new Server();
  let held = { inside: 2, links: {} as Record<string, number> };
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
  const fixture = (name: string) => {
    server.answer("entity_read", FIXTURES[name]);
  };
  const linksIn = (n: number, key: string) => {
    held.links[key] = n;
  };
  const asked = (verb: string) => server.asked(verb) as Record<string, unknown>[];
  const retryIn = async (label: string) => {
    const heading = await screen.findByRole("heading", { name: `${label} could not load` });
    fireEvent.click(within(heading.closest("[role=alert]") as HTMLElement).getByRole("button", { name: "Retry" }));
  };
  const placeholder = async (block: string) => {
    await waitFor(() => {
      const where =
        block === "Entity"
          ? one("[data-slot=entity-stand]")
          : one("section[aria-labelledby=h-in] [data-slot=skeleton]");
      expect(block === "Entity" ? one("[data-slot=skeleton]", where as HTMLElement) : where).toBeTruthy();
    });
  };
  const loadMoreIn = async (heading: string, times: number) => {
    for (let n = 0; n < times; n++) {
      const before = all("li", groupIn(heading)).length;
      const group = groupIn(heading) as HTMLElement;
      fireEvent.click(within(group).getByRole("button", { name: /^More/ }));
      await waitFor(() => expect(all("li", groupIn(heading)).length).toBeGreaterThan(before));
    }
  };
  const loadMoreContents = async (times: number) => {
    for (let n = 1; n <= times; n++) {
      await waitFor(() => expect(childRows().length).toBeGreaterThan(0));
      fireEvent.click(within(contents()).getByRole("button", { name: "Load more" }));
      await waitFor(() => expect(asked("graph_query").filter((b) => b.parent)).toHaveLength(n + 1));
    }
  };
  const hint = (kind: string, key: string, names: string) => {
    const model = structuredClone(sample("ontology_ui")) as UiModel;
    const found = model.kinds?.find((k) => k.name === kind);
    if (found) found.ui = { ...(found.ui ?? {}), [key]: names.split(", ") };
    server.answer("ontology_ui", model);
  };
  const shape = (el: Element | null | undefined) => el?.getAttribute("data-shape");

  Background(({ Given, And }) => {
    Given("today is {string}", (_ctx, day: string) => {
      const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date(y, m - 1, d, 12));
    });
    And("the server answers from the contract samples", () => {
      server = new Server().install();
      held = { inside: 2, links: {} };
      server.answerWith("graph_query", holding(held));
    });
  });

  ScenarioOutline(
    "The header names the entity, and the page asks for the whole body",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
      When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
      Then(`the page says "<title>"`, () => says(vars.title as string));
      And(`the header shows the kind "<kind>" and the ref "<ref>"`, () => {
        expect(text(one("[data-slot=entity-header] [data-slot=kind-pill]"))).toBe(vars.kind);
        expect(text(one("[data-slot=entity-header] [data-slot=entity-ref]"))).toBe(vars.ref);
      });
      And(`the page asked for the whole body of "<ref>"`, () =>
        waitFor(() => expect(server.askedQuery("entity_read")[0]).toEqual({ ref: vars.ref, full: "true" })),
      );
    },
  );

  ScenarioOutline(
    "The breadcrumb runs from the kind through the ancestors to the entity",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
      When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
      Then(`the breadcrumb reads "<crumbs>"`, () =>
        waitFor(() => expect(crumbs().getAllByRole("listitem").map(text).join(" / ")).toBe(vars.crumbs)),
      );
      And(`the breadcrumb links "<link>" to "<href>"`, () =>
        expect(
          crumbs()
            .getByRole("link", { name: vars.link as string })
            .getAttribute("href"),
        ).toBe(vars.href),
      );
    },
  );

  ScenarioOutline("The summary line is the kind's summary fields, in order", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the summary line reads "<line>"`, () =>
      waitFor(() => expect(text(one("[data-slot=entity-header] [data-slot=lede]"))).toBe(vars.line)),
    );
  });

  ScenarioOutline("The status chip takes its shape from the ontology", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the header status reads "<status>" with the "<shape>" shape`, () =>
      waitFor(() => {
        const chip = one("[data-slot=entity-meta] [data-slot=status]");
        expect(text(chip)).toBe(vars.status);
        expect(shape(chip)).toBe(vars.shape);
      }),
    );
  });

  ScenarioOutline("A restricted or low-trust entity says so in its header", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "restricted"`, () => fixture("restricted"));
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the header shows the chip "<chip>"`, () =>
      waitFor(() =>
        expect(all("[data-slot=entity-meta] > :is([data-slot=chip], [data-slot=lock])").map(text)).toContain(
          vars.chip as string,
        ),
      ),
    );
  });

  ScenarioOutline(
    "The field panel keeps the ontology's order, drops hidden, empty and long fields, and joins fields that belong together",
    ({ Given, When, Then }, vars) => {
      Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
      When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
      Then(`the panel rows read "<rows>"`, () =>
        waitFor(() => expect(rowLabels().map(text).join(", ")).toBe(vars.rows)),
      );
    },
  );

  ScenarioOutline("A kind's ui hints reorder and hide panel rows", ({ Given, When, Then }, vars) => {
    Given(`the kind "project" has the ui hint "<hint>" set to "<names>"`, () =>
      hint("project", vars.hint as string, vars.names as string),
    );
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the panel rows read "<rows>"`, () => waitFor(() => expect(rowLabels().map(text).join(", ")).toBe(vars.rows)));
  });

  ScenarioOutline("Fields that belong together read as one row", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "meeting"`, () => fixture("meeting"));
    When(`the owner opens the page "/ui/e/conversation/weekly-sync"`, () => open("/ui/e/conversation/weekly-sync"));
    Then(`the panel row "<label>" reads "<value>"`, () =>
      waitFor(() => expect(text(panelValue(vars.label as string))).toBe(vars.value)),
    );
  });

  ScenarioOutline("A date reads relative to today and keeps its exact value", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the panel row "<label>" is dated "<exact>"`, () =>
      waitFor(() =>
        expect(
          panelValue(vars.label as string)
            .querySelector("time")
            ?.getAttribute("title"),
        ).toBe(vars.exact),
      ),
    );
  });

  ScenarioOutline("A value in a class is a status with a shape", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "task"`, () => fixture("task"));
    When(`the owner opens the page "/ui/e/task/draft-the-schedule"`, () => open("/ui/e/task/draft-the-schedule"));
    Then(`the panel row "<label>" has the "<shape>" shape`, () =>
      waitFor(() =>
        expect(shape(panelValue(vars.label as string).querySelector("[data-slot=status]"))).toBe(vars.shape),
      ),
    );
  });

  ScenarioOutline("A list of strings is tags", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the panel row "<label>" has the tags "<tags>"`, () =>
      waitFor(() =>
        expect(
          all("[data-slot=tag]", panelValue(vars.label as string))
            .map(text)
            .join(", "),
        ).toBe(vars.tags),
      ),
    );
  });

  ScenarioOutline("An object is a disclosure of its items", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the panel row "<label>" opens a disclosure of "<items>"`, () =>
      waitFor(() => expect(text(panelValue(vars.label as string).querySelector("details summary"))).toBe(vars.items)),
    );
  });

  ScenarioOutline("Sensitivity is a lock chip", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the panel row "sensitivity" is a lock chip reading "<level>"`, () =>
      waitFor(() => expect(text(panelValue("sensitivity").querySelector("[data-slot=lock]"))).toBe(vars.level)),
    );
  });

  ScenarioOutline(
    "The body is a row per block, with the entities each names beside it",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server reads the entity fixture "letter"`, () => fixture("letter"));
      When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
      Then("the body has 4 paragraphs", () => waitFor(() => expect(all("[data-slot=par]")).toHaveLength(4)));
      And(`the paragraph <n> links "<text>" to "<href>"`, () => {
        const first = paragraph(Number(vars.n)).firstElementChild as HTMLElement;
        expect(
          within(first)
            .getByRole("link", { name: vars.text as string })
            .getAttribute("href"),
        ).toBe(vars.href);
      });
      And(`the margin of paragraph <n> reads "<margin>"`, () =>
        expect(glosses(Number(vars.n)).map(glossName).join(" / ")).toBe(vars.margin),
      );
    },
  );

  ScenarioOutline("A paragraph with no link has no margin", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then("the paragraph <n> has no margin", () =>
      waitFor(() => {
        expect(paragraph(Number(vars.n))).toBeTruthy();
        expect(glosses(Number(vars.n))).toHaveLength(0);
        expect(one("aside", paragraph(Number(vars.n)))).toBeNull();
      }),
    );
  });

  ScenarioOutline("A link with no target waits, and a private one is a word", ({ Given, When, Then, And }, vars) => {
    Given(`the server reads the entity fixture "letter"`, () => fixture("letter"));
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the margin row "<row>" has the "<shape>" shape`, () =>
      waitFor(() => {
        const gloss = glosses(2).find((g) => glossName(g).startsWith(vars.row as string));
        expect(shape(gloss?.querySelector("[data-slot=status]"))).toBe(vars.shape);
      }),
    );
    And(`the paragraph 2 has no link named "<written>"`, () =>
      expect(
        within(paragraph(2).firstElementChild as HTMLElement).queryByRole("link", { name: vars.written as string }),
      ).toBeNull(),
    );
  });

  Scenario("The sample's body links the person it mentions", ({ When, Then, And }) => {
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then("the body has 1 paragraphs", () => waitFor(() => expect(all("[data-slot=par]")).toHaveLength(1)));
    And(`the paragraph 1 links "Robin Vale" to "/ui/e/person/robin-vale"`, () => {
      const first = paragraph(1).firstElementChild as HTMLElement;
      expect(within(first).getByRole("link", { name: "Robin Vale" }).getAttribute("href")).toBe(
        "/ui/e/person/robin-vale",
      );
    });
    And(`the margin of paragraph 1 reads "Robin Vale: mentioned"`, () =>
      expect(glosses(1).map(glossName).join(" / ")).toBe("Robin Vale: mentioned"),
    );
  });

  ScenarioOutline("A body the server cut says so and lists its sections", ({ Given, When, Then, And }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the body says "Showing the lead and outline"`, () =>
      waitFor(() => expect(text(one("[data-slot=body-cut]"))).toBe("Showing the lead and outline")),
    );
    And(`the outline lists "<sections>"`, () =>
      expect(all("[aria-label=Outline] li").map(text).join(", ")).toBe((vars.sections as string) ?? ""),
    );
  });

  ScenarioOutline("An entity with no body does not draw the sheet", ({ Given, When, Then, And }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the page shows "No body. This entity has fields and links but no text."`, () =>
      shows("No body. This entity has fields and links but no text."),
    );
    And("the page has no body sheet", () => expect(one("article[aria-label=Body]")).toBeNull());
  });

  ScenarioOutline("The footer says when it was written, its version and its files", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the footer reads "<footer>"`, () =>
      waitFor(() => expect(all("[data-slot=entity-footer] > span").map(text).join(" / ")).toBe(vars.footer)),
    );
  });

  ScenarioOutline(
    "Links out are grouped by the field that holds them, then by the body's mentions",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
      When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
      Then(`the links group "<group>" says "<sub>"`, () =>
        waitFor(() => expect(text(one("[data-slot=group-head] span", groupOut(vars.group as string)))).toBe(vars.sub)),
      );
      And(`the links group "<group>" lists "<titles>"`, () =>
        expect(titles(groupOut(vars.group as string))).toBe(vars.titles),
      );
    },
  );

  Scenario("Links that the server left out are counted", ({ Given, When, Then }) => {
    Given(`the server reads the entity fixture "letter"`, () => fixture("letter"));
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the page shows "3 more links are not shown."`, () => shows("3 more links are not shown."));
  });

  ScenarioOutline(
    "Linked from has a group for each field of another kind that links in, with an exact total",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server holds <held> entities that link in through "<key>"`, () =>
        linksIn(Number(vars.held), vars.key as string),
      );
      When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
      Then(`the linked-from group "<group>" says "<line>"`, () =>
        waitFor(() => expect(text(one("[data-slot=group-head] span", groupIn(vars.group as string)))).toBe(vars.line)),
      );
      And(`the linked-from group "<group>" lists "<titles>"`, () =>
        expect(titles(groupIn(vars.group as string))).toBe(vars.titles),
      );
      And(`the linked-from group "<group>" offers "<button>"`, () =>
        expect(text(one("[data-slot=group-head] button", groupIn(vars.group as string)))).toBe(vars.button ?? ""),
      );
    },
  );

  ScenarioOutline("Each group asks for its own newest five", ({ When, Then }, vars) => {
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the page asked who links in through "<key>", 5 at a time`, () =>
      waitFor(() => {
        const [type, edge] = (vars.key as string).split(".");
        const want = type && edge ? { type, edge } : { edge: "mention" };
        expect(asked("graph_query")).toContainEqual({
          backlinks_of: "project/acme-rollout",
          ...want,
          order: "-when",
          limit: 5,
        });
      }),
    );
  });

  ScenarioOutline("All N opens the group inline and pages twenty at a time", ({ Given, When, And, Then }, vars) => {
    Given(`the server holds 45 entities that link in through "conversation.projects"`, () =>
      linksIn(45, "conversation.projects"),
    );
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    And(`the owner opens "All 45" in the linked-from group "conversation"`, async () => {
      const group = await waitFor(() => {
        const found = groupIn("conversation");
        if (!found) throw new Error("the group is not drawn yet");
        return found;
      });
      fireEvent.click(within(group).getByRole("button", { name: "All 45" }));
    });
    Then(`the linked-from group "conversation" shows 20 rows`, () =>
      waitFor(() => expect(all("li", groupIn("conversation"))).toHaveLength(20)),
    );
    When(`the owner loads more in the linked-from group "conversation" <times> times`, () =>
      loadMoreIn("conversation", Number(vars.times)),
    );
    Then(`the linked-from group "conversation" shows <rows> rows`, () =>
      waitFor(() => expect(all("li", groupIn("conversation"))).toHaveLength(Number(vars.rows))),
    );
  });

  ScenarioOutline("A group with no entity is not drawn", ({ Given, When, Then }, vars) => {
    Given(`the server holds <held> entities that link in through "conversation.projects"`, () =>
      linksIn(Number(vars.held), "conversation.projects"),
    );
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the page has no linked-from group "<group>"`, async () => {
      await waitFor(() => expect(asked("graph_query").length).toBeGreaterThan(3));
      await waitFor(() => expect(one("section[aria-labelledby=h-in] [data-slot=skeleton]")).toBeNull());
      expect(groupIn(vars.group as string)).toBeUndefined();
    });
  });

  Scenario("Nothing links in", ({ Given, When, Then }) => {
    Given(`the server holds 0 entities that link in through "mention"`, () => linksIn(0, "mention"));
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the page shows "Nothing links here."`, () => shows("Nothing links here."));
  });

  ScenarioOutline(
    "A container lists what it holds, newest first, twenty at a time, counted by kind",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
      And("the server holds 2 entities inside the entity", () => {
        held.inside = 2;
      });
      When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
      Then(`the page asked for the contents of "<ref>" newest first, 20 at a time`, () =>
        waitFor(() =>
          expect(asked("graph_query").find((b) => b.parent === vars.ref)).toMatchObject({
            order: "-when",
            limit: 20,
            counts: ["type"],
          }),
        ),
      );
      And("the contents find asked for the summary fields of every kind in the ontology", () => {
        const wanted = [...new Set(((sample("ontology_ui") as UiModel).kinds ?? []).flatMap((k) => k.summary ?? []))];
        expect(wanted.length).toBeGreaterThan(0);
        expect(asked("graph_query").find((b) => b.parent === vars.ref)?.fields).toEqual(wanted);
      });
      And(`the contents table columns read "Title, Kind, Summary, Written"`, () =>
        waitFor(() =>
          expect(within(contents()).getAllByRole("columnheader").map(text).join(", ")).toBe(
            "Title, Kind, Summary, Written",
          ),
        ),
      );
      And(`the contents count line reads "decision 1 · task 1"`, () =>
        expect(text(one("[data-slot=contains-counts]"))).toBe("decision 1 · task 1"),
      );
    },
  );

  ScenarioOutline("A child row has its kind and the summary its kind declares", ({ Given, When, Then }, vars) => {
    Given("the server holds 2 entities inside the entity", () => {
      held.inside = 2;
    });
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the contents row "<title>" reads "<cells>"`, () =>
      waitFor(() => {
        const row = childRows().find((r) => text(r.querySelector("a")) === vars.title) as HTMLElement;
        const [, kind, summary, written] = all("td", row);
        expect([text(kind), text(summary), text(written)].join(" / ")).toBe(vars.cells);
      }),
    );
  });

  ScenarioOutline(
    "A child row wears the stamp of the kind its ref names, though the find sends no type",
    ({ Given, When, Then }, vars) => {
      Given("the server holds 2 entities inside the entity", () => {
        held.inside = 2;
      });
      When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
      Then(`the contents row "<title>" has the stamp "<stamp>"`, () =>
        waitFor(() => {
          const row = childRows().find((r) => text(r.querySelector("a")) === vars.title) as HTMLElement;
          expect(text(row.querySelector("[data-slot=stamp]"))).toBe(vars.stamp);
        }),
      );
    },
  );

  ScenarioOutline(
    "An inline kind that links in gets no group and no failed read",
    ({ Given, When, Then, And }, vars) => {
      Given(`the server reads the entity fixture "person"`, () => fixture("person"));
      When(`the owner opens the page "/ui/e/person/robin-vale"`, () => open("/ui/e/person/robin-vale"));
      Then(`the page did not ask who links in from the kind "<kind>"`, async () => {
        await waitFor(() => expect(asked("graph_query")).toContainEqual(expect.objectContaining({ edge: "mention" })));
        expect(asked("graph_query").filter((b) => b.type === vars.kind)).toEqual([]);
      });
      And(`the page shows "Nothing links here."`, () => shows("Nothing links here."));
    },
  );

  ScenarioOutline("A long container pages by the cursor", ({ Given, When, Then }, vars) => {
    Given("the server holds 45 entities inside the entity", () => {
      held.inside = 45;
    });
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then("the contents show 20 rows", () => waitFor(() => expect(childRows()).toHaveLength(20)));
    When("the owner loads more contents <times> times", () => loadMoreContents(Number(vars.times)));
    Then("the contents show <rows> rows", () => waitFor(() => expect(childRows()).toHaveLength(Number(vars.rows))));
  });

  ScenarioOutline("A leaf has no contents", ({ Given, When, Then }, vars) => {
    Given(`the server reads the entity fixture "<fixture>"`, () => fixture(vars.fixture as string));
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then("the page has no contents section", async () => {
      await shows("Created");
      expect(one("section[aria-label=Contains]")).toBeNull();
    });
  });

  ScenarioOutline("An entity the server cannot find is a tile with its ref", ({ Given, When, Then, And }, vars) => {
    Given(`the server refuses "entity_read" once with "not_found"`, () => {
      server.refuseOnce("entity_read", "not_found");
    });
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the page says "Not found"`, () => says("Not found"));
    And(`the page shows "No entity <ref> exists."`, () => shows(`No entity ${vars.ref} exists.`));
  });

  ScenarioOutline("A private entity is withheld, with no field and no body", ({ Given, When, Then, And }, vars) => {
    Given(`the server refuses "entity_read" once with "private_withheld"`, () => {
      server.refuseOnce("entity_read", "private_withheld");
    });
    When(`the owner opens the page "/ui/e/<ref>"`, () => open(`/ui/e/${vars.ref}`));
    Then(`the page shows "Private entity, withheld. The UI reads at normal visibility."`, () =>
      shows("Private entity, withheld. The UI reads at normal visibility."),
    );
    And(`the page shows "<ref>"`, () => shows(vars.ref as string));
    And("the page has no field panel", () => expect(one("dl.spec")).toBeNull());
    And("the page has no body sheet", () => expect(one("article[aria-label=Body]")).toBeNull());
  });

  Scenario("A locked vault says so and offers no retry", ({ Given, When, Then }) => {
    Given(`the server refuses "entity_read" once with "vault_locked"`, () => {
      server.refuseOnce("entity_read", "vault_locked");
    });
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the page says "The vault is locked"`, () => says("The vault is locked"));
  });

  Scenario("An entity that fails to load says so and can be retried", ({ Given, When, Then, And }) => {
    Given(`the server refuses "entity_read" once with "bad_request"`, () => {
      server.refuseOnce("entity_read", "bad_request");
    });
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the page shows "This entity could not load"`, () => shows("This entity could not load"));
    When(`the owner presses Retry in the block "This entity"`, () => retryIn("This entity"));
    Then(`the page does not show "This entity could not load"`, () =>
      waitFor(() => absent("This entity could not load")),
    );
    And(`the page says "Acme Rollout"`, () => says("Acme Rollout"));
  });

  ScenarioOutline("A group that fails says so alone and can be retried", ({ Given, And, When, Then }, vars) => {
    Given(`the server refuses "graph_query" once for the kind "<kind>" with "bad_request"`, () => {
      server.refuseWhen("graph_query", "bad_request", (body) => (body as { type?: string }).type === vars.kind);
    });
    And(`the server holds 3 entities that link in through "<other>"`, () => linksIn(3, vars.other as string));
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the page shows "Linked from <kind> could not load"`, () => shows(`Linked from ${vars.kind} could not load`));
    And(`the linked-from group "<group>" lists "<titles>"`, () =>
      waitFor(() => expect(titles(groupIn(vars.group as string))).toBe(vars.titles)),
    );
    When(`the owner presses Retry in the block "Linked from <kind>"`, () => retryIn(`Linked from ${vars.kind}`));
    Then(`the page does not show "Linked from <kind> could not load"`, () =>
      waitFor(() => absent(`Linked from ${vars.kind} could not load`)),
    );
  });

  ScenarioOutline("A block that waits shows a placeholder where it will be", ({ Given, When, Then }, vars) => {
    Given(`the server never answers "<verb>"`, () => {
      server.hang(vars.verb as string);
    });
    When(`the owner opens the page "/ui/e/project/acme-rollout"`, () => open("/ui/e/project/acme-rollout"));
    Then(`the block "<block>" shows a placeholder`, () => placeholder(vars.block as string));
  });
});
