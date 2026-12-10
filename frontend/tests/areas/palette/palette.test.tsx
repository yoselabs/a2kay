import { describeFeature, loadFeature } from "@amiceli/vitest-cucumber";
import { screen, within } from "@testing-library/react";
import { expect } from "vitest";
import "../../steps/theme";
import { freshBrowser, World } from "../../steps/world";

const feature = await loadFeature("tests/areas/palette/palette.feature"); // relative to frontend/, vitest's cwd

const nameOf = (kind: string): HTMLElement => {
  const name = screen.getAllByText(kind).find((el) => el.getAttribute("data-slot") === "kind-pill");
  if (!name) throw new Error(`no kind pill for ${kind}`);
  return name;
};
const stampOf = (kind: string): HTMLElement => {
  const stamp = nameOf(kind).previousElementSibling;
  if (!(stamp instanceof HTMLElement) || stamp.getAttribute("data-slot") !== "stamp")
    throw new Error(`no stamp beside ${kind}`);
  return stamp;
};
const hueOf = (el: HTMLElement): string => {
  const hue = [...el.classList].find((c) => /^k[0-7]$/.test(c));
  if (!hue) throw new Error("no hue class");
  return hue;
};

const section = (id: string): HTMLElement => {
  const el = document.getElementById(id);
  if (!el) throw new Error(`no palette section ${id}`);
  return el;
};

describeFeature(feature, ({ Background, Scenario, ScenarioOutline, AfterEachScenario }) => {
  // The Background runs in its own describe BEFORE the scenario's hooks: build the world first, reset it after each scenario.
  const world = new World();
  freshBrowser();
  AfterEachScenario(() => {
    world.close();
    freshBrowser();
  });
  const reopen = () => world.open("/ui/palette");

  Background(({ Given }) => {
    Given("the owner opens the palette", reopen);
  });
  Scenario("The theme toggle flips the page", () => {}); // every step is a shared step from steps/theme.tsx
  Scenario("The theme choice is remembered when the page is opened again", ({ And }) => {
    And("the owner opens the palette again", reopen);
  });
  Scenario("A light choice is remembered too", ({ And }) => {
    And("the owner opens the palette again", reopen);
  });
  Scenario("A kind's stamp keeps its letters and its hue", ({ When, And, Then }) => {
    Then("the stamp of {string} reads {string}", (_ctx, kind: string, letters: string) => {
      expect(stampOf(kind).textContent).toBe(letters);
    });
    And("the stamp and the name of {string} share one hue", (_ctx, kind: string) => {
      expect(hueOf(stampOf(kind))).toBe(hueOf(nameOf(kind)));
      world.hues.set(kind, hueOf(stampOf(kind)));
    });
    When("the owner opens the palette again", reopen);
    Then("the stamp of {string} has the hue it had before", (_ctx, kind: string) => {
      expect(hueOf(stampOf(kind))).toBe(world.hues.get(kind));
    });
  });
  // An outline's phrases are written out in it: a shared `Step` does not match there (the library compares keywords).
  const shapeOf = (label: string, shape: string) => {
    const status = within(section("status")).getByText(label);
    expect(status.getAttribute("data-shape")).toBe(shape);
  };
  const reads = (label: string, text: string) => {
    const term = within(section("fields")).getByText(label, { selector: "dt" });
    expect(term.nextElementSibling?.textContent).toBe(text);
  };
  const markdown = () => section("markdown").querySelector<HTMLElement>("[data-slot=markdown]") as HTMLElement;
  ScenarioOutline("A preset status keeps the shape it was drawn with", ({ Then }, vars) => {
    Then(`the status "<label>" has the "<shape>" shape`, () => shapeOf(vars.label as string, vars.shape as string));
  });
  ScenarioOutline("A free label takes its shape from the classes and the due date", ({ Then }, vars) => {
    Then(`the status "<label>" has the "<shape>" shape`, () => shapeOf(vars.label as string, vars.shape as string));
  });
  ScenarioOutline("A field value reads by its type, counted from the demo day", ({ Then }, vars) => {
    Then(`the value labelled "<label>" reads "<text>"`, () => reads(vars.label as string, vars.text as string));
  });
  ScenarioOutline("A markdown body shows raw markup as text", ({ Then }, vars) => {
    Then(`the markdown sample shows "<markup>" as plain text`, () => {
      const markup = vars.markup as string;
      expect(markdown().textContent).toContain(markup);
      const tag = /^<(\w+)/.exec(markup)?.[1] as string;
      expect(markdown().querySelector(tag)).toBeNull();
    });
  });
  ScenarioOutline("A markdown link keeps only a safe address", ({ Then }, vars) => {
    Then(`the markdown sample links "<name>" to "<href>"`, () => {
      const link = within(markdown()).getByRole("link", { name: vars.name as string });
      expect(link.getAttribute("href")).toBe(vars.href);
    });
  });
  ScenarioOutline("A markdown link with a script address is only its words", ({ Then }, vars) => {
    Then(`the markdown sample has no link named "<name>"`, () => {
      expect(within(markdown()).queryByRole("link", { name: vars.name as string })).toBeNull();
      expect(markdown().textContent).toContain(vars.name as string);
    });
  });
});
