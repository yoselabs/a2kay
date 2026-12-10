import { describeFeature, loadFeature } from "@amiceli/vitest-cucumber";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect } from "vitest";
import { freshBrowser, World } from "../steps/world";

const feature = await loadFeature("tests/features/page-shell.feature"); // relative to frontend/, vitest's cwd

const bar = () => within(screen.getByRole("navigation", { name: "Pages" }));
const searchBox = () => screen.getByRole("searchbox", { name: "Search the vault" });

describeFeature(feature, ({ Scenario, ScenarioOutline, AfterEachScenario }) => {
  const world = new World();
  freshBrowser();
  AfterEachScenario(() => {
    world.close();
    freshBrowser();
  });
  // An outline's steps carry their `<variable>` in the phrase; a shared `Step` does not match there (the library compares keywords),
  // so the phrases of an outline are written out in it, the same bodies each time.
  const links = (page: string) => {
    expect(bar().getByRole("link", { name: page })).toBeTruthy();
  };
  const marks = (page: string) =>
    waitFor(() => expect(bar().getByRole("link", { name: page }).getAttribute("aria-current")).toBe("page"));
  const press = (key: string) => {
    fireEvent.keyDown(document.activeElement ?? document.body, { key });
  };
  const focus = (state: string) => {
    expect(document.activeElement === searchBox()).toBe(state === "focused");
  };

  ScenarioOutline("The bar links to each page", ({ Given, Then }, vars) => {
    Given(`the owner opens the page "/ui/palette"`, () => world.open("/ui/palette"));
    Then(`the bar links to "<page>"`, () => links(vars.page));
  });
  ScenarioOutline("Following a bar link opens that page and marks it", ({ Given, When, Then }, vars) => {
    Given(`the owner opens the page "/ui/palette"`, () => world.open("/ui/palette"));
    When(`the owner follows the bar link "<page>"`, () => {
      fireEvent.click(bar().getByRole("link", { name: vars.page }));
    });
    Then(`the bar marks "<page>" as the current page`, () => marks(vars.page));
  });
  Scenario("The slash key goes to the search box", ({ Given, When, Then }) => {
    Given(`the owner opens the page "/ui/palette"`, () => world.open("/ui/palette"));
    When(`the owner presses "/"`, () => press("/"));
    Then(`the search box is "focused"`, () => focus("focused"));
  });
  Scenario("Escape leaves the search box", ({ Given, And, When, Then }) => {
    Given(`the owner opens the page "/ui/palette"`, () => world.open("/ui/palette"));
    And(`the owner presses "/"`, () => press("/"));
    When(`the owner presses "Escape"`, () => press("Escape"));
    Then(`the search box is "not focused"`, () => focus("not focused"));
  });
  ScenarioOutline("A page that does not exist is explained, inside the bar", ({ Given, Then, And }, vars) => {
    Given(`the owner opens the page "<path>"`, () => world.open(vars.path));
    Then(`the page says "Not found"`, async () => {
      expect(await screen.findByRole("heading", { level: 1, name: "Not found" })).toBeTruthy();
    });
    And(`the bar links to "Work"`, () => links("Work"));
  });
});
