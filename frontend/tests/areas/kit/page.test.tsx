import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it } from "vitest";
import { App } from "@/app/app";
import { useTheme } from "@/shared/lib/theme";

beforeEach(() => {
  localStorage.clear();
  document.documentElement.classList.remove("dark");
  useTheme.setState({ theme: "light" });
  window.history.replaceState({}, "", "/ui/kit");
});
afterEach(cleanup);

it("the kit route opens the kit page", async () => {
  render(<App />);
  expect(await screen.findByRole("heading", { level: 1, name: "Kit" })).toBeTruthy();
  expect(window.location.pathname).toBe("/ui/kit");
});

it("the kit page shows each part: tokens, the shadcn components, the pieces and the body", async () => {
  render(<App />);
  for (const name of [
    "Theme tokens",
    "Kit components",
    "Kind stamp",
    "Status",
    "Pages' own pieces",
    "Field list",
    "Markdown body",
  ]) {
    expect(await screen.findByRole("heading", { level: 2, name })).toBeTruthy();
  }
});

it("both themes are on the page at once, one panel each", async () => {
  const { container } = render(<App />);
  await screen.findByRole("heading", { level: 1, name: "Kit" });
  expect(container.querySelectorAll("[data-slot=palette].light")).toHaveLength(1);
  expect(container.querySelectorAll("[data-slot=palette].dark")).toHaveLength(1);
});
