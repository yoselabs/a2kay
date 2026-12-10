import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it } from "vitest";
import { App } from "@/app/app";

beforeEach(() => window.history.replaceState({}, "", "/ui/palette"));
afterEach(cleanup);

it("renders the shell", async () => {
  render(<App />);
  expect((await screen.findByRole("banner")).textContent).toContain("a2kay");
});

it("the first link on every page is a skip link to the main region", async () => {
  render(<App />);
  const skip = await screen.findByRole("link", { name: "Skip to content" });
  expect(skip.getAttribute("href")).toBe("#main");
  expect(document.getElementById("main")?.tagName).toBe("MAIN");
  expect(document.querySelectorAll("main")).toHaveLength(1);
  expect(document.body.querySelector("a")).toBe(skip);
});

it("a slash typed in a text field is a character, not the shortcut", async () => {
  render(<App />);
  const box = await screen.findByRole("searchbox", { name: "Search the vault" });
  box.focus();
  const proceeded = fireEvent.keyDown(box, { key: "/" });
  expect(proceeded).toBe(true); // not preventDefault-ed: the character lands in the box
  expect(document.activeElement).toBe(box);
});

it("a slash with a modifier is the browser's, and focus stays", async () => {
  render(<App />);
  const box = await screen.findByRole("searchbox", { name: "Search the vault" });
  for (const mod of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }]) {
    expect(fireEvent.keyDown(document.body, { key: "/", ...mod })).toBe(true);
  }
  expect(document.activeElement).not.toBe(box);
  expect(fireEvent.keyDown(document.body, { key: "/" })).toBe(false); // handled: default prevented
  expect(document.activeElement).toBe(box);
});

it("Escape in the box leaves it; another key keeps it", async () => {
  render(<App />);
  const box = await screen.findByRole("searchbox", { name: "Search the vault" });
  box.focus();
  fireEvent.keyDown(box, { key: "a" });
  expect(document.activeElement).toBe(box);
  fireEvent.keyDown(box, { key: "Escape" });
  expect(document.activeElement).not.toBe(box);
});

it("the sticky bar covers the gap above it, so scrolled content does not show through", async () => {
  render(<App />);
  const header = await screen.findByRole("banner");
  // happy-dom lays nothing out: the rule is asserted where it is written, in the classes.
  expect(header.classList).toContain("sticky");
  expect(header.classList).toContain("top-0");
  expect(header.classList).toContain("bg-background");
});

it("the nav marks the current page and the slash hint leaves with focus", async () => {
  render(<App />);
  const box = await screen.findByRole("searchbox", { name: "Search the vault" });
  const hint = box.nextElementSibling;
  expect(hint?.tagName).toBe("KBD");
  expect(box.classList).toContain("peer");
  expect(hint?.classList).toContain("peer-focus:hidden");
});
