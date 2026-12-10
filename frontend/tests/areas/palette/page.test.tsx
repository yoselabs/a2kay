import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it } from "vitest";
import { App } from "@/app/app";
import { useTheme } from "@/shared/lib/theme";

beforeEach(() => {
  localStorage.clear();
  document.documentElement.classList.remove("dark");
  useTheme.setState({ theme: "light" });
  window.history.replaceState({}, "", "/ui/palette");
});
afterEach(cleanup);

it("the palette route opens the palette", async () => {
  render(<App />);
  expect(await screen.findByRole("heading", { level: 1, name: "Palette" })).toBeTruthy();
  expect(window.location.pathname).toBe("/ui/palette");
});

it("the palette shows each section of the foundation", async () => {
  render(<App />);
  for (const name of [
    "Colour",
    "Kind accent",
    "Status",
    "Depth",
    "Type scale",
    "Spacing",
    "Buttons",
    "Inputs",
    "Badges",
    "Card",
    "Table",
    "Tabs",
    "Tooltip",
    "Loading",
    "Empty state",
    "Entity header",
    "Board column",
    "Error views",
    "Field values",
    "Markdown body",
  ]) {
    expect(await screen.findByRole("heading", { level: 2, name })).toBeTruthy();
  }
});

it("a nav link scrolls to its section and a section scrolled into view is marked current", async () => {
  const scrolled: string[] = [];
  Element.prototype.scrollIntoView = function (this: Element) {
    scrolled.push(this.id);
  };
  let fire: IntersectionObserverCallback = () => {};
  globalThis.IntersectionObserver = class {
    constructor(cb: IntersectionObserverCallback) {
      fire = cb;
    }
    observe() {}
    disconnect() {}
    unobserve() {}
    takeRecords() {
      return [];
    }
  } as unknown as typeof IntersectionObserver;
  render(<App />);
  const link = await screen.findByRole("link", { name: "Table" });
  fireEvent.click(link);
  expect(scrolled).toEqual(["table"]);
  act(() =>
    fire(
      [{ isIntersecting: true, target: document.getElementById("table") } as unknown as IntersectionObserverEntry],
      {} as IntersectionObserver,
    ),
  );
  expect(link.getAttribute("aria-current")).toBe("true");
});
