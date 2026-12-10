import { describeFeature, loadFeature } from "@amiceli/vitest-cucumber";
import { screen } from "@testing-library/react";
import { expect } from "vitest";
import "../steps/theme";
import { freshBrowser, World } from "../steps/world";

const feature = await loadFeature("tests/features/palette.feature"); // relative to frontend/, vitest's cwd

const nameOf = (kind: string): HTMLElement => {
  const name = screen.getAllByText(kind).find((el) => el.classList.contains("kind"));
  if (!name) throw new Error(`no kind pill for ${kind}`);
  return name;
};
const stampOf = (kind: string): HTMLElement => {
  const stamp = nameOf(kind).previousElementSibling;
  if (!(stamp instanceof HTMLElement) || !stamp.classList.contains("stamp")) throw new Error(`no stamp beside ${kind}`);
  return stamp;
};
const hueOf = (el: HTMLElement): string => {
  const hue = [...el.classList].find((c) => /^k[0-7]$/.test(c));
  if (!hue) throw new Error("no hue class");
  return hue;
};

describeFeature(feature, ({ Background, Scenario, AfterEachScenario }) => {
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
});
